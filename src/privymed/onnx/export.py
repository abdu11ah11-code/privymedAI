"""Export a fine-tuned checkpoint to ONNX, check parity, quantise to int8 (Milestone 9).

Usage::

    uv run privymed-onnx-export                          # registry primary -> models/onnx/<name>
    uv run privymed-onnx-export --checkpoint models/roberta_s7 --out models/onnx/roberta_s7

Writes ``model.fp32.onnx`` (exported graph, fp32 weights), ``model.int8.onnx`` (dynamic
int8 quantisation of the fp32 graph: weights stored as 8-bit integers with a scale per
tensor, activations quantised on the fly at run time), the tokenizer and config files, and
``privymed_onnx_record.json`` (source weights hash, versions, parity statistics).

Parity is checked on real dev windows: max |logit difference| and argmax agreement
between PyTorch fp32 and each ONNX file. Dev only; never reads test splits.
"""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from privymed.config import find_repo_root
from privymed.detectors.transformer import selected_checkpoint, weights_sha256
from privymed.logging_utils import get_logger, setup_logging

log = get_logger(__name__)
OPSET = 17
PARITY_DOCS = 64  # dev documents whose windows are compared
COPY_FILES = (
    "config.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "privymed_train_record.json",
)


def export_fp32(checkpoint: Path, out: Path) -> None:
    """Export a token-classification checkpoint to an fp32 ONNX graph and check it.

    The graph takes ``input_ids`` and ``attention_mask`` and returns ``logits``,
    with dynamic batch and sequence axes.
    """
    import torch
    from transformers import AutoModelForTokenClassification, AutoTokenizer

    model = AutoModelForTokenClassification.from_pretrained(checkpoint, dtype=torch.float32)
    model.eval()
    tokenizer = AutoTokenizer.from_pretrained(checkpoint, use_fast=True)

    class LogitsOnly(torch.nn.Module):
        """ONNX graphs return tensors, not ModelOutput objects."""

        def __init__(self, inner: Any) -> None:
            super().__init__()
            self.inner = inner

        def forward(self, input_ids: Any, attention_mask: Any) -> Any:
            return self.inner(input_ids=input_ids, attention_mask=attention_mask).logits

    sample = tokenizer(
        ["Pt Ayesha Khan seen 12/03/2024.", "Call 0300-1234567 for a follow-up visit."],
        padding=True,
        return_tensors="pt",
    )
    torch.onnx.export(
        LogitsOnly(model),
        (sample["input_ids"], sample["attention_mask"]),
        str(out),
        input_names=["input_ids", "attention_mask"],
        output_names=["logits"],
        dynamic_axes={
            "input_ids": {0: "batch", 1: "sequence"},
            "attention_mask": {0: "batch", 1: "sequence"},
            "logits": {0: "batch", 1: "sequence"},
        },
        opset_version=OPSET,
        dynamo=False,  # TorchScript exporter: mature for BERT-style encoders
    )
    import onnx

    onnx.checker.check_model(str(out))


def quantize_int8(fp32: Path, out: Path) -> None:
    """Dynamically quantise an fp32 ONNX model's weights to int8, writing ``out``."""
    from onnxruntime.quantization import QuantType, quantize_dynamic
    from onnxruntime.quantization.shape_inference import quant_pre_process

    pre = out.with_suffix(".pre.onnx")
    try:
        quant_pre_process(str(fp32), str(pre))  # shape inference + clean-up before quantising
        quantize_dynamic(str(pre), str(out), weight_type=QuantType.QInt8)
    finally:
        pre.unlink(missing_ok=True)  # review M9-M11: no stray file on failure


def parity(
    checkpoint: Path,
    onnx_files: Sequence[Path],
    texts: Sequence[str],
    max_length: int = 512,
    stride: int = 64,
) -> dict[str, Any]:
    """Compare PyTorch fp32 logits with each ONNX file on the same padded windows."""
    import onnxruntime as ort
    import torch
    from transformers import AutoModelForTokenClassification, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(checkpoint, use_fast=True)
    model = AutoModelForTokenClassification.from_pretrained(checkpoint, dtype=torch.float32)
    model.eval()
    enc = tokenizer(
        list(texts),
        truncation=True,
        max_length=max_length,
        stride=stride,
        return_overflowing_tokens=True,
        padding=True,
        return_tensors="np",
    )
    ids, mask = enc["input_ids"].astype(np.int64), enc["attention_mask"].astype(np.int64)
    with torch.inference_mode():
        ref = model(input_ids=torch.from_numpy(ids), attention_mask=torch.from_numpy(mask))
    ref_logits = ref.logits.float().numpy()
    real = mask.astype(bool)
    out: dict[str, Any] = {"windows": int(ids.shape[0]), "tokens": int(real.sum())}
    for path in onnx_files:
        sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        got = sess.run(["logits"], {"input_ids": ids, "attention_mask": mask})[0]
        diff = np.abs(got - ref_logits)[real]
        agree = (got.argmax(-1) == ref_logits.argmax(-1))[real]
        out[path.name] = {
            "max_abs_logit_diff": float(diff.max()),
            "mean_abs_logit_diff": float(diff.mean()),
            "argmax_agreement": float(agree.mean()),
            "argmax_disagreements": int((~agree).sum()),
        }
    return out


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Export a checkpoint to ONNX (fp32 + int8).")
    parser.add_argument("--checkpoint", type=Path, help="default: primary in selected_models")
    parser.add_argument("--out", type=Path, help="default: models/onnx/<checkpoint name>")
    args = parser.parse_args(argv)
    setup_logging("INFO")
    root = find_repo_root()
    ckpt = args.checkpoint or selected_checkpoint("primary")
    ckpt = ckpt if ckpt.is_absolute() else root / ckpt
    out_dir = args.out or Path("models/onnx") / ckpt.name
    out_dir = out_dir if out_dir.is_absolute() else root / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    fp32, int8 = out_dir / "model.fp32.onnx", out_dir / "model.int8.onnx"

    t0 = time.perf_counter()
    export_fp32(ckpt, fp32)
    t_export = time.perf_counter() - t0
    t0 = time.perf_counter()
    quantize_int8(fp32, int8)
    t_quant = time.perf_counter() - t0
    for name in COPY_FILES:
        if (ckpt / name).is_file():
            shutil.copy2(ckpt / name, out_dir / name)

    from privymed.io import read_documents

    cfg = json.loads((ckpt / "privymed_train_record.json").read_text(encoding="utf-8"))
    window = {k: int(cfg["config"][k]) for k in ("max_length", "stride")}
    dev = read_documents(root / "data/synthetic/v1/dev.jsonl")
    # Review M9-M2: the first 64 dev documents are all single-window, so the longest ones
    # are added to exercise padding across windows of different documents.
    sample = dev[:PARITY_DOCS] + sorted(dev[PARITY_DOCS:], key=lambda d: -len(d.text))[:2]
    par = parity(ckpt, [fp32, int8], [d.text for d in sample], **window)

    import onnx
    import onnxruntime
    import torch

    record: dict[str, Any] = {
        "source_checkpoint": ckpt.relative_to(root).as_posix(),
        "source_weights_sha256": weights_sha256(ckpt),
        "opset": OPSET,
        "exporter": "torch.onnx.export (TorchScript, dynamo=False)",
        "quantization": "onnxruntime quantize_dynamic, QInt8 weights, per-tensor",
        "files": {p.name: {"bytes": p.stat().st_size, "sha256": _sha256(p)} for p in (fp32, int8)},
        "parity_dev_docs": len(sample),
        "windowing": window,
        "parity": par,
        "seconds": {"export": round(t_export, 1), "quantize": round(t_quant, 1)},
        "versions": {
            "torch": torch.__version__,
            "onnx": onnx.__version__,
            "onnxruntime": onnxruntime.__version__,
            "python": platform.python_version(),
        },
    }
    (out_dir / "privymed_onnx_record.json").write_text(
        json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    for name, f in record["files"].items():
        log.info("%s: %.1f MB", name, f["bytes"] / 1e6)
    for name in (fp32.name, int8.name):
        log.info("parity %s: %s", name, par[name])


def _sha256(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


if __name__ == "__main__":
    main()

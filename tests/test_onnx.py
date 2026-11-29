"""ONNX Runtime detector (Milestone 9). Model-dependent tests skip when no export exists
(fresh clone / CI: run ``privymed-onnx-export`` first); the others always run."""

from __future__ import annotations

import subprocess
import sys
from typing import Any

import numpy as np
import pytest

from privymed.config import find_repo_root
from privymed.onnx.runtime import (
    OnnxDetector,
    OnnxTokenClassifier,
    WindowTokenizer,
    default_model_dir,
)

ROOT = find_repo_root()
MODEL_DIR = ROOT / default_model_dir()
DEV = ROOT / "data/synthetic/v1/dev.jsonl"
needs_model = pytest.mark.skipif(
    not (MODEL_DIR / "model.int8.onnx").is_file(), reason="run privymed-onnx-export first"
)
LONG = (
    "Progress note. Pt Ayesha Khan reviewed on ward 4 by Dr. Imran Malik. " * 30
    + "Contact 0300-1234567, email sara.ali@gmail.com."
)  # > 512 tokens: two windows
TEXTS = [
    "Pt Ayesha Khan (DOB 05/03/1984) seen by Dr. Imran Malik at City Care Hospital.",
    "Call 0300-1234567 or email ayesha.khan@gmail.com. CNIC 35202-1234567-8.",
    "No identifiers in this sentence at all.",
    LONG,
]
WINDOW_KW: dict[str, Any] = dict(
    truncation=True, max_length=512, stride=64,
    return_overflowing_tokens=True, return_offsets_mapping=True,
)  # fmt: skip


def test_unknown_variant_params_and_int8_batching_rejected() -> None:
    from privymed.evaluation.runner import SYSTEMS

    with pytest.raises(ValueError):
        OnnxDetector(variant="fp16")
    with pytest.raises(ValueError):
        SYSTEMS["onnx"](variant="int8", batch=4)
    with pytest.raises(ValueError, match="batch composition"):
        OnnxDetector(variant="int8", batch_size=8)
    assert OnnxDetector(variant="int8").batch_size == 1
    assert OnnxDetector(variant="fp32").batch_size == 32


def test_numpy_softmax_scores_match_reference() -> None:
    from scipy.special import softmax

    rng = np.random.default_rng(0)
    logits = rng.normal(scale=5.0, size=(3, 7, 19)).astype(np.float32)
    logits[0, 0, 4] = 1000.0  # must not overflow

    class FakeSession:
        def run(self, _names, _feeds):  # type: ignore[no-untyped-def]
            return [logits.copy()]

    conf, ids = OnnxTokenClassifier(FakeSession(), tokenizer=None)._scores(
        np.zeros((3, 7), np.int64), np.ones((3, 7), np.int64)
    )
    ref = softmax(logits.astype(np.float64), axis=-1)
    assert (ids == ref.argmax(-1)).all()
    assert np.allclose(conf, ref.max(-1), atol=1e-6)


@needs_model
def test_window_tokenizer_matches_transformers() -> None:
    transformers = pytest.importorskip("transformers")
    texts = list(TEXTS)
    if DEV.is_file():
        from privymed.io import read_documents

        texts += [d.text for d in read_documents(DEV)]  # all dev documents
    hf = transformers.AutoTokenizer.from_pretrained(MODEL_DIR, use_fast=True)
    a = WindowTokenizer(MODEL_DIR)(texts, **WINDOW_KW)
    b = hf(texts, **WINDOW_KW)
    assert a["input_ids"] == [list(x) for x in b["input_ids"]]
    assert a["attention_mask"] == [list(x) for x in b["attention_mask"]]
    assert a["offset_mapping"] == [[tuple(o) for o in x] for x in b["offset_mapping"]]
    assert a["overflow_to_sample_mapping"] == list(b["overflow_to_sample_mapping"])
    assert a["overflow_to_sample_mapping"].count(3) >= 2  # LONG really is multi-window
    pad_a = WindowTokenizer(MODEL_DIR).pad(
        {"input_ids": a["input_ids"][:4], "attention_mask": a["attention_mask"][:4]}, "np"
    )
    pad_b = hf.pad(
        {"input_ids": b["input_ids"][:4], "attention_mask": b["attention_mask"][:4]},
        return_tensors="np",
    )
    assert (pad_a["input_ids"] == pad_b["input_ids"]).all()
    assert (pad_a["attention_mask"] == pad_b["attention_mask"]).all()


@needs_model
def test_onnx_fp32_matches_pytorch_span_for_span_incl_multi_window() -> None:
    pytest.importorskip("torch")
    from privymed.detectors.transformer import TransformerDetector

    torch_spans = TransformerDetector(device="cpu").detect_batch(TEXTS)
    onnx_spans = OnnxDetector(variant="fp32").detect_batch(TEXTS)
    for a, b in zip(torch_spans, onnx_spans, strict=True):
        assert [s.key for s in a] == [s.key for s in b]
        assert all(abs(x.score - y.score) < 1e-4 for x, y in zip(a, b, strict=True))


@needs_model
def test_int8_output_independent_of_batch_companions() -> None:
    det = OnnxDetector(variant="int8", threads=2)
    alone = [[s.key for s in det.detect(t)] for t in TEXTS]
    together = [[s.key for s in d] for d in det.detect_batch(TEXTS)]
    reversed_ = [[s.key for s in d] for d in det.detect_batch(TEXTS[::-1])][::-1]
    assert alone == together == reversed_
    assert det.config()["file_sha256"]


@needs_model
def test_onnx_path_does_not_import_torch_or_transformers() -> None:
    code = (
        "import sys\n"
        "from privymed.onnx.runtime import OnnxDetector\n"
        "OnnxDetector(variant='fp32', threads=1).detect('Pt Ayesha Khan, 0300-1234567.')\n"
        "print('torch' in sys.modules, 'transformers' in sys.modules)\n"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True, cwd=ROOT
    ).stdout.split()
    assert out == ["False", "False"]

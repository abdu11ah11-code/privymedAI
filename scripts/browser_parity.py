"""Parity of the in-browser pipeline (model v2.0) with Python, on v2 dev.

Usage: uv run python scripts/browser_parity.py   (needs `npm ci` in web/, the v2 dataset and
models/onnx/openmed_small_v2_s42 with model.web.onnx: python -m privymed.onnx.web)

1. Tokenizer: Python WindowTokenizer vs the JavaScript DeBERTa tokenizer, on every dev note
   plus edge cases (emoji, accents, Urdu, whitespace, a 3-window note, empty text): token ids
   and cleaned offsets must match exactly.
2. Pipeline: the JavaScript pipeline (onnxruntime-web, WebAssembly, rules and fusion) on every
   dev note, scored with the standard evaluator and compared note by note with the Python
   hybrid on the same model file, and with the server's hybrid (fp32).

Notes are split over --workers processes. Dev texts are passed through a temporary directory
that is deleted afterwards. Writes counts and metrics only, to
reports/eval/v2/browser_parity_dev_web.json.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CHECKPOINT = "models/openmed_small_v2_s42"
MODEL_DIR = ROOT / "models/onnx/openmed_small_v2_s42"
OUT = ROOT / "reports/eval/v2/browser_parity_dev_web.json"
EDGE_CASES = [
    "Note \U0001f600 for Zo\u00eb N\u00fa\u00f1ez \u2014 call +92 (300) 1234567.\n\n\tNext line  ",
    "Zoe\u0308 Nu\u0301n\u0303ez,  \u00a0 two\u2003 spaces\u00a0x "
    "\u0645\u0631\u06cc\u0636 \u062e\u0627\u0646 \U0001f468\u200d\u2695\ufe0f\U0001f600 end",
    "Literal [MASK] and [UNK][SEP] tokens, a \u2581 sign, <0x0A>.",
    "Progress note. Pt Ayesha Khan reviewed on ward 4 by Dr. Imran Malik. " * 80
    + "Call 0300-1234567.",
    "",
    "   ",
    "\n",
]


def _node(script: str, *args: Path) -> subprocess.Popen[str]:
    return subprocess.Popen(
        ["node", f"web/scripts/{script}", *map(str, args)],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
    )  # fmt: skip


def _result(proc: subprocess.Popen[str]) -> dict[str, Any]:
    out, err = proc.communicate()
    if proc.returncode != 0:
        raise SystemExit("node failed:\n" + err[-2000:])
    result: dict[str, Any] = json.loads(out.strip().splitlines()[-1])
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    from privymed.evaluation.metrics import evaluate
    from privymed.evaluation.runner import _git_state
    from privymed.hybrid.fusion import HybridDetector
    from privymed.io import read_documents
    from privymed.onnx.runtime import WindowTokenizer
    from privymed.schema import EntityType, Span
    from privymed.training.alignment import clean_offsets

    if shutil.which("node") is None:
        raise SystemExit("node not found")
    git = _git_state(ROOT)
    docs = read_documents(ROOT / "data/synthetic/v2/dev.jsonl")
    tmp = Path(tempfile.mkdtemp(prefix="privymed_parity_"))
    try:
        tok = WindowTokenizer(MODEL_DIR)
        tok.configure(512, 64)
        expected = []
        for text in [d.text for d in docs] + EDGE_CASES:
            enc = tok([text], truncation=True, max_length=512, stride=64,
                      return_overflowing_tokens=True, return_offsets_mapping=True)  # fmt: skip
            expected.append({"text": text, "windows": [
                {"ids": ids, "offsets": [list(o) for o in clean_offsets(text, offs)]}
                for ids, offs in zip(enc["input_ids"], enc["offset_mapping"], strict=True)
            ]})  # fmt: skip
        (tmp / "tok.json").write_text(json.dumps(expected), encoding="utf-8")
        tokenizer = _result(
            _node("tokenizer_parity.ts", MODEL_DIR / "tokenizer.json", tmp / "tok.json")
        )
        print(json.dumps(tokenizer), flush=True)

        procs = []
        for w in range(args.workers):
            texts = [{"doc_id": d.doc_id, "text": d.text} for d in docs[w :: args.workers]]
            (tmp / f"texts{w}.json").write_text(json.dumps(texts), encoding="utf-8")
            procs.append(
                _node("pipeline_parity.ts", MODEL_DIR / "model.web.onnx",
                      MODEL_DIR / "tokenizer.json", MODEL_DIR / "config.json",
                      tmp / f"texts{w}.json", tmp / f"preds{w}.json")
            )  # fmt: skip
        seconds = [_result(p)["seconds"] for p in procs]
        raw: dict[str, Any] = {}
        for w in range(args.workers):
            raw |= json.loads((tmp / f"preds{w}.json").read_text(encoding="utf-8"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    js = {
        k: [Span(start=s["start"], end=s["end"], label=EntityType(s["label"]), source="browser")
            for s in v]
        for k, v in raw.items()
    }  # fmt: skip

    def python(backend: str) -> dict[str, list[Span]]:
        det = HybridDetector(checkpoint=CHECKPOINT, backend=backend, v2=True, batch_size=8)
        spans = det.detect_batch([d.text for d in docs])
        return {d.doc_id: s for d, s in zip(docs, spans, strict=True)}

    def score(preds: dict[str, list[Span]]) -> dict[str, Any]:
        metrics = evaluate(docs, preds)
        m = metrics.micro("strict")
        return {
            "precision": round(m.precision, 4), "recall": round(m.recall, 4),
            "f1": round(m.f1, 4), "leaked_chars": metrics.leaked_chars,
            "identical_docs_vs_browser": sum(
                {s.key for s in js[d.doc_id]} == {s.key for s in preds[d.doc_id]} for d in docs
            ),
        }  # fmt: skip

    report = {
        "dataset": "v2",
        "split": "dev",
        "git": git,
        "web_model": json.loads(
            (MODEL_DIR / "privymed_web_record.json").read_text(encoding="utf-8")
        )["files"],
        "tokenizer_parity": tokenizer,
        "docs": len(docs),
        "gold_chars": evaluate(docs, js).gold_chars,
        "wasm_seconds_per_worker": seconds,
        "browser": score(js),
        "python_same_model": score(python("onnx-web")),
        "python_server_fp32": score(python("onnx")),
    }
    OUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()

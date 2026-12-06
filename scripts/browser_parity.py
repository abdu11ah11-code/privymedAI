"""Parity of the in-browser pipeline with Python, on dev (Milestone 11).

Usage: uv run python scripts/browser_parity.py   (needs `npm ci` in web/ and the ONNX export)

1. Tokenizer: Python WindowTokenizer vs the JavaScript RoBERTa tokenizer, on every dev
   document plus edge cases (emoji, accents, whitespace, a 3-window note, empty text):
   token ids and cleaned offsets must match exactly.
2. Pipeline: the JavaScript pipeline (onnxruntime-web, WebAssembly, int8, rule A) on every
   dev document, scored with the standard evaluator and compared document by document with
   the Python reference run of the same configuration
   (privymed-eval --system hybrid --param backend=onnx-int8 --param regex_snap=0
    --param regex_add=0 --split dev).

Dev texts are passed through a temporary directory that is deleted afterwards. Writes
counts and metrics only to reports/eval/browser_parity_dev_<variant>.json (--variant int8|fp32;
fp32 isolates port errors from int8 kernel differences between runtimes).
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "models/onnx/roberta_s7"
REFERENCES = {
    "int8": "hybrid_v1_dev_backendonnx-int8_regex_add0_regex_snap0",
    "fp32": "hybrid_v1_dev_backendonnx_regex_add0_regex_snap0",
}
EDGE_CASES = [
    "Note \U0001f600 for Zoë Núñez — call +92 (300) 1234567.\n\n\tNext line  ",
    "Progress note. Pt Ayesha Khan reviewed on ward 4 by Dr. Imran Malik. " * 30
    + "Call 0300-1234567.",
    "",
    "   ",
]


def _ok(res: subprocess.CompletedProcess[str]) -> None:
    if res.returncode != 0:
        raise SystemExit("node failed:\n" + res.stderr[-2000:])


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--variant", choices=sorted(REFERENCES), default="int8")
    parser.add_argument(
        "--reports",
        default="reports/eval",
        help="reference report and output dir (model v1.1: reports/eval/v1.1)",
    )
    args = parser.parse_args()
    variant, reports = args.variant, ROOT / args.reports
    reference = REFERENCES[variant]
    from privymed.evaluation.metrics import evaluate
    from privymed.evaluation.predictions import read_predictions
    from privymed.evaluation.runner import _git_state
    from privymed.io import read_documents
    from privymed.onnx.runtime import WindowTokenizer
    from privymed.schema import EntityType, Span
    from privymed.training.alignment import clean_offsets

    if shutil.which("node") is None:
        raise SystemExit("node not found")
    docs = read_documents(ROOT / "data/synthetic/v1/dev.jsonl")
    tmp = Path(tempfile.mkdtemp(prefix="privymed_parity_"))
    try:
        # 1. tokenizer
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
        res = subprocess.run(
            ["node", "web/scripts/tokenizer_parity.ts", str(MODEL_DIR / "tokenizer.json"),
             str(tmp / "tok.json")],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=False,
        )  # fmt: skip
        _ok(res)
        tokenizer = json.loads(res.stdout.strip().splitlines()[-1])

        # 2. pipeline
        (tmp / "texts.json").write_text(
            json.dumps([{"doc_id": d.doc_id, "text": d.text} for d in docs]), encoding="utf-8"
        )
        res = subprocess.run(
            ["node", "web/scripts/pipeline_parity.ts", str(MODEL_DIR / f"model.{variant}.onnx"),
             str(MODEL_DIR / "tokenizer.json"), str(MODEL_DIR / "config.json"),
             str(tmp / "texts.json"), str(tmp / "preds.json")],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=False,
        )  # fmt: skip
        _ok(res)
        run = json.loads(res.stdout.strip().splitlines()[-1])
        raw = json.loads((tmp / "preds.json").read_text(encoding="utf-8"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    js = {
        k: [Span(start=s["start"], end=s["end"], label=EntityType(s["label"]), source="browser")
            for s in v]
        for k, v in raw.items()
    }  # fmt: skip
    ref = read_predictions(ROOT / "reports/eval/preds" / f"{reference}.jsonl")
    identical = sum({s.key for s in js[d.doc_id]} == {s.key for s in ref[d.doc_id]} for d in docs)
    only_js = sum(len({s.key for s in js[d.doc_id]} - {s.key for s in ref[d.doc_id]}) for d in docs)
    only_py = sum(len({s.key for s in ref[d.doc_id]} - {s.key for s in js[d.doc_id]}) for d in docs)
    metrics = evaluate(docs, js)
    m = metrics.micro("strict")
    ref_report = json.loads((reports / f"{reference}.json").read_text(encoding="utf-8"))
    report = {
        "split": "dev",
        "git": _git_state(ROOT),
        "tokenizer_parity": tokenizer,
        "pipeline": {
            "docs": len(docs),
            "seconds_single_thread_wasm": run["seconds"],
            "identical_docs_vs_python": identical,
            "spans_only_browser": only_js,
            "spans_only_python": only_py,
            "browser_strict": {"precision": round(m.precision, 4), "recall": round(m.recall, 4),
                               "f1": round(m.f1, 4)},
            "browser_leaked_chars": metrics.leaked_chars,
            "python_reference": reference,
            "variant": variant,
            "python_strict_f1": round(ref_report["metrics"]["strict"]["micro"]["f1"], 4),
            "python_leaked_chars": ref_report["metrics"]["leaked_chars"],
            "gold_chars": ref_report["metrics"]["gold_chars"],
        },
    }  # fmt: skip
    out = reports / f"browser_parity_dev_{variant}.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()

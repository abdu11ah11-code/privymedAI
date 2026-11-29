"""Browser feasibility of the int8 ONNX model (Milestone 9). Dev only.

Usage::

    cd tools/browser_bench && npm install      # once: onnxruntime-web (pinned)
    uv run python scripts/browser_feasibility.py [--docs 100]

Runs ``tools/browser_bench/bench.mjs`` under Node with **onnxruntime-web's WebAssembly
backend** — the same engine a browser runs — at 1 thread (the browser default: threaded
WebAssembly needs a cross-origin-isolated page) and 4 threads (best case with COOP/COEP
headers). Measures model file size, session creation time, per-document latency and Node
process memory, and checks that per-token predictions match ONNX Runtime CPU in Python.

Not measured (stated, not estimated): download time over a real network, tokenisation in
JavaScript (the windows are tokenised in Python and passed as ids), GPU/WebGPU backends,
and behaviour in a specific browser. Writes reports/eval/browser_feasibility.json.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "models/onnx/roberta_s7"
BENCH = ROOT / "tools/browser_bench/bench.mjs"
WARMUP = 5


def main() -> None:
    import onnxruntime as ort
    from transformers import AutoTokenizer

    from privymed.io import read_documents

    parser = argparse.ArgumentParser()
    parser.add_argument("--docs", type=int, default=100)
    parser.add_argument("--variant", default="int8", choices=["int8", "fp32"])
    args = parser.parse_args()
    model = MODEL_DIR / f"model.{args.variant}.onnx"
    docs = read_documents(ROOT / "data/synthetic/v1/dev.jsonl")[: args.docs + WARMUP]
    tok = AutoTokenizer.from_pretrained(MODEL_DIR, use_fast=True)
    windows: list[list[list[int]]] = []
    for d in docs:  # same windowing as the runner: 512 tokens, stride 64
        enc = tok(d.text, truncation=True, max_length=512, stride=64,
                  return_overflowing_tokens=True)  # fmt: skip
        windows.append([list(map(int, ids)) for ids in enc["input_ids"]])

    sess = ort.InferenceSession(str(model), providers=["CPUExecutionProvider"])
    reference = [
        [
            sess.run(
                ["logits"],
                {
                    "input_ids": np.array([w], np.int64),
                    "attention_mask": np.ones((1, len(w)), np.int64),
                },
            )[0]
            .argmax(-1)[0]
            .tolist()
            for w in doc
        ]
        for doc in windows[WARMUP:]
    ]
    inputs = MODEL_DIR / "browser_inputs.json"  # git-ignored (models/), token ids only
    inputs.write_text(json.dumps({"warmup": WARMUP, "docs": [{"windows": w} for w in windows]}))

    runs: dict[str, Any] = {}
    for threads in (1, 4):
        out = MODEL_DIR / f"browser_out_t{threads}.json"
        subprocess.run(
            ["node", str(BENCH), str(model), str(inputs), str(out), str(threads)],
            check=True, cwd=BENCH.parent,
        )  # fmt: skip
        res = json.loads(out.read_text(encoding="utf-8"))
        got = res.pop("argmax")
        tokens = agree = 0
        for doc_ref, doc_got in zip(reference, got, strict=True):
            for w_ref, w_got in zip(doc_ref, doc_got, strict=True):
                tokens += len(w_ref)
                agree += sum(a == b for a, b in zip(w_ref, w_got, strict=True))
        res["argmax_agreement_vs_python_ort"] = {"tokens": tokens, "agree": agree}
        res["latency_ms"] = {k: round(v, 1) for k, v in res["latency_ms"].items()}
        res["memory_mb"] = {k: round(v) for k, v in res["memory_mb"].items()}
        res["load_ms"] = round(res["load_ms"])
        runs[f"wasm_t{threads}"] = res
        print(f"wasm threads={threads}: p50 {res['latency_ms']['p50']} ms, "
              f"p95 {res['latency_ms']['p95']} ms, load {res['load_ms']} ms, "
              f"agreement {agree}/{tokens}")  # fmt: skip

    pkg = json.loads((BENCH.parent / "package.json").read_text(encoding="utf-8"))
    report = {
        "split": "dev",
        "variant": args.variant,
        "model_mb": round(model.stat().st_size / 1e6, 1),
        "latency_docs": args.docs,
        "windows": sum(len(w) for w in windows[WARMUP:]),
        "onnxruntime_web": pkg.get("dependencies", {}).get("onnxruntime-web"),
        "runs": runs,
        "not_measured": [
            "network download time",
            "JavaScript tokenisation",
            "WebGPU / GPU backends",
            "a specific browser (engine measured under Node)",
        ],
    }
    path = ROOT / "reports/eval/browser_feasibility.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"report: {path.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()

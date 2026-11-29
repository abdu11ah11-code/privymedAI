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
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "tools/browser_bench/bench.mjs"
WARMUP = 5


def main() -> None:
    import onnxruntime as ort

    from privymed.evaluation.runner import _git_state
    from privymed.io import read_documents
    from privymed.onnx.runtime import OnnxDetector, WindowTokenizer, default_model_dir

    if shutil.which("node") is None:  # review M9-M8: fail with a clear message
        raise SystemExit("node not found on PATH")
    if not (BENCH.parent / "node_modules" / "onnxruntime-web").is_dir():
        raise SystemExit("run `npm ci` in tools/browser_bench first")
    model_dir = ROOT / default_model_dir()

    parser = argparse.ArgumentParser()
    parser.add_argument("--docs", type=int, default=100)
    parser.add_argument("--variant", default="int8", choices=["int8", "fp32"])
    args = parser.parse_args()
    model = model_dir / f"model.{args.variant}.onnx"
    docs = read_documents(ROOT / "data/synthetic/v1/dev.jsonl")[: args.docs + WARMUP]
    window = OnnxDetector(model_dir=model_dir, variant=args.variant).windowing()
    tok = WindowTokenizer(model_dir)  # same tokenizer and windowing as the detector
    windows: list[list[list[int]]] = []
    for d in docs:
        enc = tok([d.text], truncation=True, return_overflowing_tokens=True,
                  return_offsets_mapping=True, **window)  # fmt: skip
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
    # Review M9-M10: token ids of dev documents are reversible, so they go to a temporary
    # directory that is deleted afterwards — never next to a model that may be published.
    tmp = Path(tempfile.mkdtemp(prefix="privymed_browser_"))
    runs: dict[str, Any] = {}
    try:
        inputs = tmp / "inputs.json"
        inputs.write_text(json.dumps({"warmup": WARMUP, "docs": [{"windows": w} for w in windows]}))
        for threads in (1, 4):
            out = tmp / f"out_t{threads}.json"
            subprocess.run(
                ["node", str(BENCH), str(model), str(inputs), str(out), str(threads)],
                check=True, cwd=BENCH.parent,
            )  # fmt: skip
            runs[f"wasm_t{threads}"] = json.loads(out.read_text(encoding="utf-8"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for threads in (1, 4):
        res = runs[f"wasm_t{threads}"]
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
        print(f"wasm threads={threads}: p50 {res['latency_ms']['p50']} ms, "
              f"p95 {res['latency_ms']['p95']} ms, load {res['load_ms']} ms, "
              f"agreement {agree}/{tokens}")  # fmt: skip

    pkg = json.loads((BENCH.parent / "package.json").read_text(encoding="utf-8"))
    report = {
        "split": "dev",
        "git": _git_state(ROOT),
        "variant": args.variant,
        "windowing": window,
        "python_onnxruntime": ort.__version__,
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
            "browser tab memory (Node RSS includes Node itself and the model buffer)",
        ],
        "notes": [
            "p95 is a percentile (linear interpolation), not the maximum",
            "token disagreements compare onnxruntime-web with Python onnxruntime of a "
            "different version: kernels and version are confounded",
        ],
    }
    path = ROOT / "reports/eval/browser_feasibility.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"report: {path.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()

"""Inference benchmark: PyTorch vs ONNX Runtime fp32 / int8 (Milestone 9). Dev only.

Usage: uv run python scripts/benchmark_inference.py [--repeats 3] [--docs 100]

Each configuration runs in a fresh subprocess so peak memory is not polluted by other
models. Per configuration:

* load time (model + tokenizer, first call excluded from latency);
* latency per document, single-document calls (the web-app pattern), after 5 warm-up
  documents, over the first ``--docs`` dev documents, repeated ``--repeats`` times —
  reported as the median over repeats of p50 / p95, plus the range of p50 across repeats;
* process memory: resident set after load and peak working set (Windows ``peak_wset``;
  ``ru_maxrss`` elsewhere); for CUDA also peak GPU memory allocated by PyTorch.

Accuracy deltas come from the standard evaluator reports (``privymed-eval --system onnx``)
and saved predictions; this script reads them and adds span-level agreement with PyTorch.
Writes reports/eval/inference_benchmark.json.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CONFIGS = [
    {"name": "torch_cuda_fp32", "backend": "torch", "device": "cuda", "threads": None},
    {"name": "torch_cpu_fp32_t4", "backend": "torch", "device": "cpu", "threads": 4},
    {"name": "torch_cpu_fp32_t2", "backend": "torch", "device": "cpu", "threads": 2},
    {"name": "onnx_fp32_t4", "backend": "onnx", "variant": "fp32", "threads": 4},
    {"name": "onnx_fp32_t2", "backend": "onnx", "variant": "fp32", "threads": 2},
    {"name": "onnx_int8_t4", "backend": "onnx", "variant": "int8", "threads": 4},
    {"name": "onnx_int8_t2", "backend": "onnx", "variant": "int8", "threads": 2},
]
PRED_FILES = {
    "torch_fp32": "transformer_v1_dev",  # registry default checkpoint (roberta_s7)
    "onnx_fp32": "onnx_v1_dev_variantfp32",
    "onnx_int8": "onnx_v1_dev_variantint8",
}


def worker(cfg: dict[str, Any], n_docs: int, repeats: int) -> dict[str, Any]:
    """Runs inside the subprocess: load one configuration, time it, report memory."""
    import psutil

    from privymed.io import read_documents

    proc = psutil.Process()
    docs = read_documents(ROOT / "data/synthetic/v1/dev.jsonl")[: n_docs + 5]
    rss0 = proc.memory_info().rss
    t0 = time.perf_counter()
    if cfg["backend"] == "torch":
        import torch

        from privymed.detectors.transformer import TransformerDetector

        if cfg["threads"]:
            torch.set_num_threads(cfg["threads"])
        det: Any = TransformerDetector(device=cfg["device"], batch_size=1)
    else:
        from privymed.onnx.runtime import OnnxDetector

        det = OnnxDetector(variant=cfg["variant"], threads=cfg["threads"], batch_size=1)
    _ = det.runner  # load
    load_s = time.perf_counter() - t0
    rss_loaded = proc.memory_info().rss
    for d in docs[:5]:  # warm-up
        det.detect(d.text)
    runs = []
    for _ in range(repeats):
        times = []
        for d in docs[5:]:
            t = time.perf_counter()
            det.detect(d.text)
            times.append((time.perf_counter() - t) * 1000)
        times.sort()
        runs.append({"p50": statistics.median(times), "p95": times[int(0.95 * (len(times) - 1))]})
    mem = proc.memory_info()
    peak = getattr(mem, "peak_wset", None)
    if peak is None:  # pragma: no cover - non-Windows
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    p50s = [r["p50"] for r in runs]
    out: dict[str, Any] = {
        "load_s": round(load_s, 2),
        "latency_ms": {
            "p50": round(statistics.median(r["p50"] for r in runs), 1),
            "p95": round(statistics.median(r["p95"] for r in runs), 1),
            "p50_range": [round(min(p50s), 1), round(max(p50s), 1)],
        },
        "memory_mb": {
            "rss_before_load": round(rss0 / 1e6),
            "rss_after_load": round(rss_loaded / 1e6),
            "peak_working_set": round(peak / 1e6),
        },
    }  # fmt: skip
    if cfg.get("device") == "cuda":
        import torch

        out["memory_mb"]["cuda_peak_allocated"] = round(torch.cuda.max_memory_allocated() / 1e6)
    return out


def agreement() -> dict[str, Any]:
    """Span-level agreement of each ONNX variant with PyTorch, plus exact report metrics."""
    from privymed.evaluation.predictions import read_predictions

    preds_dir = ROOT / "reports/eval/preds"
    ref = read_predictions(preds_dir / f"{PRED_FILES['torch_fp32']}.jsonl")
    out: dict[str, Any] = {}
    for name, stem in PRED_FILES.items():
        report = json.loads((ROOT / "reports/eval" / f"{stem}.json").read_text(encoding="utf-8"))
        m = report["metrics"]
        row: dict[str, Any] = {
            "strict_f1": round(m["strict"]["micro"]["f1"], 4),
            "strict_precision": round(m["strict"]["micro"]["precision"], 4),
            "strict_recall": round(m["strict"]["micro"]["recall"], 4),
            "leaked_chars": m["leaked_chars"],
            "gold_chars": m["gold_chars"],
            "report_git": report["git"],
        }
        if name != "torch_fp32":
            got = read_predictions(preds_dir / f"{stem}.jsonl")
            same_docs = added = removed = 0
            for doc_id, spans in ref.items():
                a = {s.key for s in spans}
                b = {s.key for s in got.get(doc_id, [])}
                same_docs += a == b
                added += len(b - a)
                removed += len(a - b)
            row["vs_torch"] = {
                "identical_docs": same_docs,
                "docs": len(ref),
                "spans_only_onnx": added,
                "spans_only_torch": removed,
            }
        out[name] = row
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--docs", type=int, default=100)
    parser.add_argument("--worker", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        cfg = next(c for c in CONFIGS if c["name"] == args.worker)
        print(json.dumps(worker(cfg, args.docs, args.repeats)))
        return

    import onnxruntime
    import psutil
    import torch

    from privymed.evaluation.runner import _git_state

    record = json.loads(
        (ROOT / "models/onnx/roberta_s7/privymed_onnx_record.json").read_text(encoding="utf-8")
    )
    results: dict[str, Any] = {}
    for cfg in CONFIGS:
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        cmd = [sys.executable, __file__, "--worker", cfg["name"],
               "--docs", str(args.docs), "--repeats", str(args.repeats)]  # fmt: skip
        proc = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=env, cwd=ROOT, check=True,
        )  # fmt: skip
        results[cfg["name"]] = json.loads(proc.stdout.strip().splitlines()[-1])
        r = results[cfg["name"]]
        print(f"{cfg['name']:<20} p50 {r['latency_ms']['p50']:>7} ms  p95 "
              f"{r['latency_ms']['p95']:>7} ms  peak {r['memory_mb']['peak_working_set']:>5} MB  "
              f"load {r['load_s']} s")  # fmt: skip
    ckpt = ROOT / "models/roberta_s7/model.safetensors"
    report = {
        "split": "dev",
        "git": _git_state(ROOT),
        "latency_docs": args.docs,
        "repeats": args.repeats,
        "sizes_mb": {
            "pytorch_safetensors_fp32": round(ckpt.stat().st_size / 1e6, 1),
            **{k: round(v["bytes"] / 1e6, 1) for k, v in record["files"].items()},
        },
        "parity": record["parity"],
        "configs": results,
        "accuracy": agreement(),
        "environment": {
            "cpu": platform.processor(),
            "physical_cores": psutil.cpu_count(logical=False),
            "logical_cores": psutil.cpu_count(logical=True),
            "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
            "torch": torch.__version__,
            "onnxruntime": onnxruntime.__version__,
            "os": platform.platform(),
        },
    }
    out = ROOT / "reports/eval/inference_benchmark.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report["accuracy"], indent=1))
    print(f"report: {out.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()

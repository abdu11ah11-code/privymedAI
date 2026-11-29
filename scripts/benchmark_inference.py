"""Inference benchmark: PyTorch vs ONNX Runtime fp32 / int8 (Milestone 9). Dev only.

Usage: uv run python scripts/benchmark_inference.py [--rounds 5] [--docs 100]

Every configuration runs in a fresh subprocess (so peak memory is not polluted by other
models), once per round; the order of configurations is shuffled in each round (seeded),
so thermal / power drift on a laptop does not favour a fixed position (review M9-I7).

Per configuration and round:

* import time (backend libraries) and load time (model + tokenizer) separately;
* latency per document, single-document calls (the web-app pattern), after 5 warm-up
  documents, over the first ``--docs`` dev documents; p50 / p95 by linear interpolation
  (``numpy.percentile``, the evaluator's method);
* process memory: resident set before imports and after load, and peak working set
  (Windows ``peak_wset``; ``ru_maxrss`` elsewhere); for CUDA, peak GPU memory allocated;
* whether PyTorch / transformers were imported (must be False for ONNX: review M9-I4).

Reported per configuration: the median over rounds and the [min, max] range across rounds.

Accuracy comes from the standard evaluator reports (``privymed-eval``) and their saved
predictions; this script adds span agreement with PyTorch, leaked characters per entity
type, and missed vs. truncated gold spans. Writes reports/eval/inference_benchmark.json.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import random
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CONFIGS: list[dict[str, Any]] = [
    {"name": "torch_cuda_fp32", "backend": "torch", "device": "cuda", "threads": None},
    {"name": "torch_cpu_fp32_t4", "backend": "torch", "device": "cpu", "threads": 4},
    {"name": "torch_cpu_fp32_t2", "backend": "torch", "device": "cpu", "threads": 2},
    {"name": "onnx_fp32_t4", "backend": "onnx", "variant": "fp32", "threads": 4},
    {"name": "onnx_fp32_t2", "backend": "onnx", "variant": "fp32", "threads": 2},
    {"name": "onnx_int8_t4", "backend": "onnx", "variant": "int8", "threads": 4},
    {"name": "onnx_int8_t2", "backend": "onnx", "variant": "int8", "threads": 2},
]
PRED_FILES = {  # privymed-eval run names
    "torch_fp32": "transformer_v1_dev",  # registry default checkpoint
    "onnx_fp32": "onnx_v1_dev_variantfp32",
    "onnx_int8": "onnx_v1_dev_variantint8",  # batch 1 (forced for int8)
}
WARMUP = 5
ORDER_SEED = 9


def worker(cfg: dict[str, Any], n_docs: int) -> dict[str, Any]:
    """Runs inside the subprocess: load one configuration, time it, report memory."""
    import numpy as np
    import psutil

    from privymed.io import read_documents

    proc = psutil.Process()
    docs = read_documents(ROOT / "data/synthetic/v1/dev.jsonl")[: n_docs + WARMUP]
    rss0 = proc.memory_info().rss
    t0 = time.perf_counter()
    if cfg["backend"] == "torch":
        import torch

        from privymed.detectors.transformer import TransformerDetector

        if cfg["threads"]:
            torch.set_num_threads(cfg["threads"])
        import_s = time.perf_counter() - t0
        det: Any = TransformerDetector(device=cfg["device"], batch_size=1)
    else:
        import onnxruntime  # noqa: F401

        from privymed.onnx.runtime import OnnxDetector

        import_s = time.perf_counter() - t0
        det = OnnxDetector(variant=cfg["variant"], threads=cfg["threads"], batch_size=1)
    t1 = time.perf_counter()
    _ = det.runner  # load model + tokenizer
    load_s = time.perf_counter() - t1
    rss_loaded = proc.memory_info().rss
    for d in docs[:WARMUP]:
        det.detect(d.text)
    times = []
    for d in docs[WARMUP:]:
        t = time.perf_counter()
        det.detect(d.text)
        times.append((time.perf_counter() - t) * 1000)
    mem = proc.memory_info()
    if sys.platform == "win32":
        peak = mem.peak_wset
    else:  # pragma: no cover - non-Windows
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    out: dict[str, Any] = {
        "import_s": import_s,
        "load_s": load_s,
        "p50_ms": float(np.percentile(times, 50)),
        "p95_ms": float(np.percentile(times, 95)),
        "rss_before_mb": rss0 / 1e6,
        "rss_after_load_mb": rss_loaded / 1e6,
        "peak_mb": peak / 1e6,
        "torch_imported": "torch" in sys.modules,
        "transformers_imported": "transformers" in sys.modules,
    }
    if cfg.get("device") == "cuda":
        import torch

        out["cuda_peak_allocated_mb"] = torch.cuda.max_memory_allocated() / 1e6
    return out


def summarise(rounds: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in rounds[0]:
        values = [r[key] for r in rounds]
        if isinstance(values[0], bool):
            out[key] = any(values)
        else:
            out[key] = {
                "median": round(statistics.median(values), 2),
                "range": [round(min(values), 2), round(max(values), 2)],
            }
    return out


def accuracy() -> dict[str, Any]:
    """Report metrics, agreement with PyTorch, per-type leak, missed vs. truncated spans."""
    from privymed.evaluation.predictions import read_predictions
    from privymed.io import read_documents

    docs = read_documents(ROOT / "data/synthetic/v1/dev.jsonl")
    preds_dir = ROOT / "reports/eval/preds"
    ref = read_predictions(preds_dir / f"{PRED_FILES['torch_fp32']}.jsonl")
    out: dict[str, Any] = {}
    for name, stem in PRED_FILES.items():
        report = json.loads((ROOT / "reports/eval" / f"{stem}.json").read_text(encoding="utf-8"))
        m = report["metrics"]
        got = read_predictions(preds_dir / f"{stem}.jsonl")
        leaked: dict[str, int] = {}
        missed: dict[str, int] = {}
        truncated: dict[str, int] = {}
        for d in docs:
            covered = {i for s in got.get(d.doc_id, []) for i in range(s.start, s.end)}
            for g in d.spans:
                lab = g.label.value
                n_leak = sum(i not in covered for i in range(g.start, g.end))
                if n_leak:
                    leaked[lab] = leaked.get(lab, 0) + n_leak
                    if n_leak == g.end - g.start:
                        missed[lab] = missed.get(lab, 0) + 1
                    else:
                        truncated[lab] = truncated.get(lab, 0) + 1
        row: dict[str, Any] = {
            "strict_f1": round(m["strict"]["micro"]["f1"], 4),
            "strict_precision": round(m["strict"]["micro"]["precision"], 4),
            "strict_recall": round(m["strict"]["micro"]["recall"], 4),
            "leaked_chars": m["leaked_chars"],
            "gold_chars": m["gold_chars"],
            "leaked_chars_by_label": dict(sorted(leaked.items())),
            "gold_spans_fully_missed": dict(sorted(missed.items())),
            "gold_spans_partly_exposed": dict(sorted(truncated.items())),
            "strict_fp_by_label": {k: v["fp"] for k, v in m["strict"]["per_label"].items()},
            "strict_fn_by_label": {k: v["fn"] for k, v in m["strict"]["per_label"].items()},
            "report_git": report["git"],
            "detector_config": {
                k: report["detector_config"].get(k) for k in ("variant", "batch_size")
            },
        }
        if name != "torch_fp32":
            same = added = removed = 0
            for doc_id, spans in ref.items():
                a = {s.key for s in spans}
                b = {s.key for s in got.get(doc_id, [])}
                same += a == b
                added += len(b - a)
                removed += len(a - b)
            row["vs_torch"] = {"identical_docs": same, "docs": len(ref),
                               "spans_only_onnx": added, "spans_only_torch": removed}  # fmt: skip
        out[name] = row
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--docs", type=int, default=100)
    parser.add_argument("--worker", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        cfg = next(c for c in CONFIGS if c["name"] == args.worker)
        print(json.dumps(worker(cfg, args.docs)))
        return

    import onnxruntime
    import psutil
    import torch

    from privymed.detectors.transformer import selected_checkpoint
    from privymed.evaluation.runner import _git_state
    from privymed.onnx.runtime import default_model_dir

    model_dir = ROOT / default_model_dir()
    record = json.loads((model_dir / "privymed_onnx_record.json").read_text(encoding="utf-8"))
    rng = random.Random(ORDER_SEED)
    per_round: dict[str, list[dict[str, Any]]] = {c["name"]: [] for c in CONFIGS}
    orders = []
    for r in range(args.rounds):
        order = [c["name"] for c in CONFIGS]
        rng.shuffle(order)
        orders.append(order)
        for name in order:
            env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
            cmd = [sys.executable, __file__, "--worker", name, "--docs", str(args.docs)]
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", env=env, cwd=ROOT)  # fmt: skip
            if proc.returncode != 0:  # review M9-M8: show the worker's error
                sys.stderr.write(proc.stderr)
                raise SystemExit(f"worker {name} failed (round {r + 1})")
            res = json.loads(proc.stdout.strip().splitlines()[-1])
            per_round[name].append(res)
            print(f"round {r + 1} {name:<20} p50 {res['p50_ms']:7.1f} ms  "
                  f"p95 {res['p95_ms']:7.1f} ms  peak {res['peak_mb']:6.0f} MB")  # fmt: skip
    ckpt = ROOT / selected_checkpoint("primary") / "model.safetensors"
    report = {
        "split": "dev",
        "git": _git_state(ROOT),
        "latency_docs": args.docs,
        "rounds": args.rounds,
        "round_orders": orders,
        "sizes_mb": {
            "pytorch_safetensors_fp32": round(ckpt.stat().st_size / 1e6, 1),
            **{k: round(v["bytes"] / 1e6, 1) for k, v in record["files"].items()},
        },
        "parity": record["parity"],
        "configs": {name: summarise(rounds) for name, rounds in per_round.items()},
        "accuracy": accuracy(),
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

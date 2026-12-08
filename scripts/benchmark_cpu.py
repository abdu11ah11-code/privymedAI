"""CPU-only throughput and memory of the hybrid (launch plan 2.3). Dev text only.

Usage: uv run python scripts/benchmark_cpu.py [--rounds 3] [--docs 300] [--label "..."]

What runs: the server's detection system, the hybrid (model v1.x) on ONNX Runtime fp32 with
the CPU execution provider only. Each worker process starts with CUDA_VISIBLE_DEVICES=""
and must not import PyTorch, so no GPU can be involved.

Configurations (each in a fresh subprocess, order shuffled per round, seeded):

* ``<model>/single_tN``: one note per call (how the web app serves a request), N ONNX threads;
* ``<model>/batch32_tN``: 32 notes per call (a batch job), N ONNX threads;

for both backbones of the hybrid (with the v1.1 rules): ``roberta_s7`` (shipped) and
``deberta_s42`` (the task 2.5 candidate), ONNX fp32 from ``models/onnx/<model>``.

Note sets (synthetic dev documents, never test):

* ``dev``: the first ``--docs`` dev notes as they are (short: ~80 words);
* ``long``: ``--docs // 5`` notes, each five consecutive dev notes joined by a blank line,
  closer to a discharge summary.

Reported per configuration and set: notes per hour (from the total wall time of the set),
for single-note calls also p50 / p95 milliseconds per note, plus model load time and peak
process memory (Windows ``peak_wset``). Median over rounds and [min, max] across rounds.
One machine, one session: timings are not deterministic. The report carries
``machine_label`` so it cannot be mistaken for a server measurement.

Writes reports/eval/v1.1/cpu_benchmark.json.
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
# roberta_s7: the shipped hybrid's backbone; deberta_s42: the candidate for task 2.5.
MODELS = ("roberta_s7", "deberta_s42")
SHAPES = [("single_t2", 1, 2), ("single_t4", 1, 4), ("single_t8", 1, 8), ("batch32_t8", 32, 8)]
CONFIGS: list[dict[str, Any]] = [
    {"name": f"{model}/{shape}", "model": model, "batch": batch, "threads": threads}
    for model in MODELS
    for shape, batch, threads in SHAPES
]
WARMUP = 5
ORDER_SEED = 23
DEFAULT_LABEL = "laptop, CPU only, not a server"


def note_sets(n_docs: int) -> dict[str, list[str]]:
    from privymed.io import read_documents

    texts = [d.text for d in read_documents(ROOT / "data/synthetic/v1/dev.jsonl")]
    long = ["\n\n".join(texts[i : i + 5]) for i in range(0, 5 * (n_docs // 5), 5)]
    return {"dev": texts[:n_docs], "long": long}


def peak_bytes() -> int:
    import psutil

    mem = psutil.Process().memory_info()
    if sys.platform == "win32":
        return int(mem.peak_wset)
    import resource  # pragma: no cover - non-Windows

    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024


def worker(cfg: dict[str, Any], n_docs: int) -> dict[str, Any]:
    """Runs inside the subprocess: build the hybrid, time both note sets, report memory."""
    import numpy as np
    import onnxruntime

    from privymed.hybrid.fusion import HybridDetector
    from privymed.onnx.runtime import OnnxDetector

    sets = note_sets(n_docs)
    t0 = time.perf_counter()
    model = OnnxDetector(
        model_dir=ROOT / "models/onnx" / cfg["model"],
        variant="fp32",
        threads=cfg["threads"],
        batch_size=cfg["batch"],
    )
    _ = model.runner  # load model + tokenizer now, not inside the first timed call
    det = HybridDetector(backend="onnx", model=model, batch_size=cfg["batch"])
    load_s = time.perf_counter() - t0
    for text in sets["dev"][:WARMUP]:
        det.detect(text)
    out: dict[str, Any] = {"load_s": load_s}
    for name, texts in sets.items():
        per_note: list[float] = []
        start = time.perf_counter()
        if cfg["batch"] == 1:
            for text in texts:
                t = time.perf_counter()
                det.detect(text)
                per_note.append((time.perf_counter() - t) * 1000)
        else:
            for i in range(0, len(texts), cfg["batch"]):
                det.detect_batch(texts[i : i + cfg["batch"]])
        total = time.perf_counter() - start
        rate = len(texts) / total * 3600
        out[name] = {"notes": len(texts), "seconds": total, "notes_per_hour": rate}
        if per_note:
            out[name]["p50_ms"] = float(np.percentile(per_note, 50))
            out[name]["p95_ms"] = float(np.percentile(per_note, 95))
    out["peak_mb"] = peak_bytes() / 1e6
    out["torch_imported"] = "torch" in sys.modules
    out["providers_available"] = onnxruntime.get_available_providers()
    out["session_providers"] = model.runner.session.get_providers()
    return out


def summarise(rounds: list[dict[str, Any]]) -> dict[str, Any]:
    def stat(values: list[float], digits: int) -> dict[str, Any]:
        return {
            "median": round(statistics.median(values), digits),
            "range": [round(min(values), digits), round(max(values), digits)],
        }

    out: dict[str, Any] = {
        "load_s": stat([r["load_s"] for r in rounds], 2),
        "peak_mb": stat([r["peak_mb"] for r in rounds], 0),
    }
    for name in ("dev", "long"):
        part: dict[str, Any] = {
            "notes": rounds[0][name]["notes"],
            "notes_per_hour": stat([r[name]["notes_per_hour"] for r in rounds], -2),
        }
        if "p50_ms" in rounds[0][name]:
            part["p50_ms"] = stat([r[name]["p50_ms"] for r in rounds], 1)
            part["p95_ms"] = stat([r[name]["p95_ms"] for r in rounds], 1)
        out[name] = part
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--docs", type=int, default=300)
    parser.add_argument("--label", default=DEFAULT_LABEL)
    parser.add_argument("--worker", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        cfg = next(c for c in CONFIGS if c["name"] == args.worker)
        print(json.dumps(worker(cfg, args.docs)))
        return

    import psutil

    from privymed.evaluation.runner import _git_state
    from privymed.release import MODEL_VERSION, RELEASE

    sets = note_sets(args.docs)
    rng = random.Random(ORDER_SEED)
    per_round: dict[str, list[dict[str, Any]]] = {c["name"]: [] for c in CONFIGS}
    orders = []
    for r in range(args.rounds):
        order = [c["name"] for c in CONFIGS]
        rng.shuffle(order)
        orders.append(order)
        for name in order:
            env = {**os.environ, "PYTHONIOENCODING": "utf-8", "CUDA_VISIBLE_DEVICES": ""}
            cmd = [sys.executable, __file__, "--worker", name, "--docs", str(args.docs)]
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", env=env, cwd=ROOT)  # fmt: skip
            if proc.returncode != 0:
                sys.stderr.write(proc.stderr)
                raise SystemExit(f"worker {name} failed (round {r + 1})")
            res = json.loads(proc.stdout.strip().splitlines()[-1])
            if res["torch_imported"] or res["session_providers"] != ["CPUExecutionProvider"]:
                raise SystemExit(f"worker {name} was not CPU-only ONNX: {res}")
            per_round[name].append(res)
            dev, long = res["dev"]["notes_per_hour"], res["long"]["notes_per_hour"]
            print(f"round {r + 1} {name:<23} dev {dev:9.0f}/h  long {long:8.0f}/h  "
                  f"peak {res['peak_mb']:5.0f} MB")  # fmt: skip
    battery = psutil.sensors_battery()
    report = {
        "machine_label": args.label,
        "release": RELEASE,
        "model_version": MODEL_VERSION,
        "system": "hybrid (v1.1 rules), ONNX Runtime fp32, CPUExecutionProvider only",
        "model_files_mb": {
            m: round((ROOT / "models/onnx" / m / "model.fp32.onnx").stat().st_size / 1e6)
            for m in MODELS
        },
        "split": "dev",
        "git": _git_state(ROOT),
        "rounds": args.rounds,
        "round_orders": orders,
        "note_sets": {
            name: {
                "notes": len(texts),
                "mean_chars": round(statistics.mean(len(t) for t in texts)),
                "mean_words": round(statistics.mean(len(t.split()) for t in texts)),
            }
            for name, texts in sets.items()
        },
        "configs": {name: summarise(rounds) for name, rounds in per_round.items()},
        "environment": {
            "cpu": platform.processor(),
            "physical_cores": psutil.cpu_count(logical=False),
            "logical_cores": psutil.cpu_count(logical=True),
            "ram_gb": round(psutil.virtual_memory().total / 1e9, 1),
            "on_ac_power": battery.power_plugged if battery else None,
            "onnxruntime_providers_available": per_round[CONFIGS[0]["name"]][0][
                "providers_available"
            ],
            "os": platform.platform(),
            "python": platform.python_version(),
        },
    }
    out = ROOT / "reports/eval/v1.1/cpu_benchmark.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"report: {out.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()

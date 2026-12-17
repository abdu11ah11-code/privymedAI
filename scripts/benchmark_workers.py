"""CPU worker processes in privymed-batch: throughput by worker count (PKLI plan, Phase 1).

    uv run --no-sync python scripts/benchmark_workers.py [--rows 1000] [--rounds 3]

Runs ``privymed-batch`` (hybrid, CPU) on the first ``--rows`` rows of the synthetic
``data/scale/wide_100k.csv`` (3 free-text columns) with 1, 2, 4 and 8 workers. The machine's
physical cores are shared out: each worker gets ``physical_cores // workers`` ONNX threads.
Each run is a fresh process; order shuffled per round (seeded). The rate is the job report's
``records_per_hour_this_run``, which includes starting the workers and loading one model per
worker. Peak memory is not measured here.

Writes reports/eval/scale/phase1_workers.json. Synthetic data only; one laptop.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import random
import statistics
import subprocess
import sys
import tempfile
from itertools import islice
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data/scale/wide_100k.csv"
WORKERS = (1, 2, 4, 8)
COLUMNS = "clinical_note,nurse_comment,discharge_advice"
ORDER_SEED = 29


def subset(rows: int, dest: Path) -> None:
    with (
        SRC.open(encoding="utf-8", newline="") as fh,
        dest.open("w", encoding="utf-8", newline="") as out,
    ):
        writer = csv.writer(out, lineterminator="\r\n")
        for row in islice(csv.reader(fh), rows + 1):
            writer.writerow(row)


def run(src: Path, workers: int, threads: int, tmp: Path) -> dict[str, Any]:
    out = tmp / f"out_w{workers}.csv"
    for p in tmp.glob(out.name + "*"):
        p.unlink()
    cmd = [sys.executable, "-m", "privymed.batch", "--input", str(src), "--output", str(out),
           "--columns", COLUMNS, "--workers", str(workers), "--threads", str(threads)]  # fmt: skip
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          cwd=ROOT, env={**os.environ, "CUDA_VISIBLE_DEVICES": ""})  # fmt: skip
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr[-2000:])
        raise SystemExit(f"{workers} workers failed")
    report: dict[str, Any] = json.loads(out.with_name(out.name + ".report.json").read_text("utf-8"))
    return report


def main() -> None:
    import psutil

    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=1000)
    parser.add_argument("--rounds", type=int, default=3)
    args = parser.parse_args()
    cores = psutil.cpu_count(logical=False) or 1
    rng = random.Random(ORDER_SEED)
    rates: dict[int, list[float]] = {w: [] for w in WORKERS}
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        src = tmp / "in.csv"
        subset(args.rows, src)
        for r in range(args.rounds):
            order = list(WORKERS)
            rng.shuffle(order)
            for w in order:
                rep = run(src, w, max(1, cores // w), tmp)
                rates[w].append(rep["records_per_hour_this_run"])
                print(
                    f"round {r + 1} workers {w}: {rep['records_per_hour_this_run']} rows/h",
                    flush=True,
                )
    battery = psutil.sensors_battery()
    report = {
        "machine_label": "laptop, CPU only, not a server",
        "input": f"first {args.rows} rows of data/scale/wide_100k.csv (synthetic), 3 text columns",
        "rounds": args.rounds,
        "threads_per_worker": {w: max(1, cores // w) for w in WORKERS},
        "rows_per_hour": {
            w: {
                "median": round(statistics.median(v), -2),
                "range": [round(min(v), -2), round(max(v), -2)],
            }
            for w, v in rates.items()
        },
        "note": "includes starting workers and loading one model per worker",
        "environment": {
            "cpu": platform.processor(),
            "physical_cores": cores,
            "logical_cores": psutil.cpu_count(logical=True),
            "ram_gb": round(psutil.virtual_memory().total / 1e9, 1),
            "on_ac_power": battery.power_plugged if battery else None,
        },
    }
    out = ROOT / "reports/eval/scale/phase1_workers.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report["rows_per_hour"], indent=2))


if __name__ == "__main__":
    main()

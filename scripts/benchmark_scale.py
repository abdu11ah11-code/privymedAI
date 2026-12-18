"""Throughput at scale of the current hybrid, CPU vs GPU (PKLI plan, Phase 0). No retraining.

Usage:
  uv run --no-sync python scripts/benchmark_scale.py --make-data      # once: synthetic data
  uv run --no-sync python scripts/benchmark_scale.py [--rounds 3] [--gpu-python PATH]

What runs: the server's hybrid (RoBERTa ``roberta_s7`` ONNX fp32 + the v1.x rules), as in
``scripts/benchmark_cpu.py``. Configurations, each in a fresh subprocess, order shuffled per
round (seeded):

* ``cpu_single_t8``: one note per call, 8 ONNX threads (how the web app serves a request);
* ``cpu_batch8_chunk512_t8``: 512 notes per call, windows sorted by length and run 8 at a
  time, 8 threads (a batch job; Phase 0 measured 32 unsorted notes per call, 3x slower);
* ``gpu_single`` / ``gpu_batch32_chunk512``: the same idea on the CUDA execution provider. Only with
  ``--gpu-python``: a separate environment with ``onnxruntime-gpu`` and its CUDA wheels.
  ``onnxruntime`` and ``onnxruntime-gpu`` install the same module, so the GPU build cannot sit
  in the project's ``api`` group next to the CPU build; the project environment is untouched.

Data (synthetic only, written to ``data/scale/``, git-ignored; never the test sets):

* ``notes``: new documents from the v1 generator, **dev template families only**, seed 2027
  (a different seed from v1, so these are not the dev set either). ``short`` = one note each
  (~dev length); ``long`` = five consecutive notes joined, closer to a discharge summary;
* ``wide_100k.csv``: 100,000 rows x 50 columns: 47 structured columns (ids, dates, numbers,
  codes) and 3 free-text columns filled from the generated notes. PrivyMed has no CSV input
  yet (launch plan 3.5): the benchmark runs the hybrid on the 3 free-text cells of each row
  (one batch of cells per call); structured columns are NOT handled and NOT timed.

Reported per configuration and set: items per hour from the set's total wall time, peak
process memory (Windows ``peak_wset``; host RAM only), model load time, and for single-note
calls p50 / p95 ms. Median and [min, max] over rounds. The 1-million figures are
EXTRAPOLATIONS from the measured rates (1e6 / rate), not measurements. One laptop, one
session, thermals vary: see the spread.

Writes reports/eval/scale/<--out> (Phase 0: phase0_benchmark.json, older configs).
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
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/scale"
NOTES = DATA / "notes_dev_families_seed2027.jsonl"
CSV_PATH = DATA / "wide_100k.csv"
MODEL = os.environ.get("PRIVYMED_BENCH_MODEL", "roberta_s7")  # set by --model for workers
V2 = os.environ.get("PRIVYMED_BENCH_V2", "0") == "1"  # hybrid v2 mode (model v2.0)
SCALE_SEED = 2027
N_NOTES = 3000
CSV_ROWS = 100_000
TEXT_COLUMNS = ("clinical_note", "nurse_comment", "discharge_advice")
# "chunk": texts per detect_batch call. Since Phase 1 the windows of one call are sorted by
# token length before they are cut into batches of "batch", so a large chunk pads little.
CONFIGS: list[dict[str, Any]] = [
    {"name": "cpu_single_t8", "device": "cpu", "batch": 1, "chunk": 1, "threads": 8},
    {"name": "cpu_batch8_chunk512_t8", "device": "cpu", "batch": 8, "chunk": 512, "threads": 8},
    {"name": "gpu_single", "device": "gpu", "batch": 1, "chunk": 1, "threads": 8},
    {"name": "gpu_batch32_chunk512", "device": "gpu", "batch": 32, "chunk": 512, "threads": 8},
    # Phase 1: also cap padded tokens per call, so long windows run in smaller batches.
    {
        "name": "gpu_batch32_tok1024",
        "device": "gpu",
        "batch": 32,
        "chunk": 512,
        "threads": 8,
        "tokens": 1024,
    },
    {
        "name": "gpu_batch32_tok4096",
        "device": "gpu",
        "batch": 32,
        "chunk": 512,
        "threads": 8,
        "tokens": 4096,
    },
]
WARMUP = 5
ORDER_SEED = 23
LABEL = "laptop (RTX 4050 Laptop GPU, 6 GB), not a server"


# ------------------------------------------------------------------ data
def make_notes() -> None:
    from privymed.data_generation.dataset import (
        DataConfig,
        assign_splits,
        generate_split,
        load_data_config,
    )
    from privymed.data_generation.families import FAMILIES
    from privymed.io import write_documents

    base = load_data_config(ROOT / "configs/data_v1.yaml")
    cfg = DataConfig.model_validate(
        {**base.model_dump(), "version": "scale_phase0", "seed": SCALE_SEED}
    )
    assignment, _ = assign_splits(FAMILIES, cfg.split_seed)
    dev = [f for f in FAMILIES if assignment[f.family_id] == "dev"]
    write_documents(NOTES, list(generate_split("dev", dev, N_NOTES, cfg)))


def _first_sentence(text: str) -> str:
    return text.split(". ")[0].strip()[:200]


def _last_sentence(text: str) -> str:
    return text.rsplit(". ", 1)[-1].strip()[:200]


def make_csv(texts: list[str], rows: int = CSV_ROWS, path: Path = CSV_PATH) -> None:
    """47 structured + 3 free-text columns; values invented by a seeded RNG."""
    rng = random.Random(SCALE_SEED)
    structured = [f"col_{i:02d}" for i in range(47)]
    header = ["row_id", *structured[1:], *TEXT_COLUMNS]
    tmp = path.with_suffix(".csv.part")
    with tmp.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        for row in range(rows):
            values: list[Any] = [row]
            for i in range(1, 47):
                kind = i % 4
                if kind == 0:
                    values.append(f"2024-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}")
                elif kind == 1:
                    values.append(round(rng.uniform(0, 300), 1))
                elif kind == 2:
                    values.append(f"C{rng.randint(10, 99)}.{rng.randint(0, 9)}")
                else:
                    values.append(rng.choice(["Y", "N", ""]))
            values.append(rng.choice(texts))
            values.append(_first_sentence(rng.choice(texts)))
            values.append(_last_sentence(rng.choice(texts)))
            writer.writerow(values)
    tmp.replace(path)


def load_sets(n_short: int, n_long: int, n_rows: int) -> dict[str, list[list[str]]]:
    """Each set is a list of work items; a work item is the texts detected for it."""
    from privymed.io import read_documents

    texts = [d.text for d in read_documents(NOTES)]
    if n_short + 5 * n_long > len(texts):
        raise SystemExit(f"need {n_short + 5 * n_long} notes, have {len(texts)}")
    rest = texts[n_short:]
    long = ["\n\n".join(rest[i : i + 5]) for i in range(0, 5 * n_long, 5)]
    rows: list[list[str]] = []
    with CSV_PATH.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            rows.append([row[c] for c in TEXT_COLUMNS if row[c]])
            if len(rows) == n_rows:
                break
    return {"short": [[t] for t in texts[:n_short]], "long": [[t] for t in long], "csv": rows}


# ------------------------------------------------------------------ worker
def peak_bytes() -> int:
    import psutil

    mem = psutil.Process().memory_info()
    if sys.platform == "win32":
        return int(mem.peak_wset)
    import resource  # pragma: no cover - non-Windows

    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024


def use_cuda() -> None:
    """GPU configs only: make OnnxDetector's session use CUDA (it asks for CPU by design)."""
    import onnxruntime as ort

    ort.preload_dlls()  # the CUDA / cuDNN DLLs from the nvidia-* wheels of the GPU venv
    cpu_only = ort.InferenceSession

    def cuda_session(path: str, opts: Any = None, providers: Any = None, **kw: Any) -> Any:
        return cpu_only(
            path, opts, providers=["CUDAExecutionProvider", "CPUExecutionProvider"], **kw
        )

    ort.InferenceSession = cuda_session


def gpu_memory_mb() -> float | None:
    """This process's GPU memory at the end of the run (nvidia-smi; None if not reported)."""
    try:
        query = ["--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"]
        out = subprocess.run(
            ["nvidia-smi", *query], capture_output=True, text=True, timeout=20, check=True
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.splitlines():
        pid, _, used = line.partition(",")
        if pid.strip() == str(os.getpid()) and used.strip().isdigit():
            return float(used.strip())
    return None


def worker(cfg: dict[str, Any], sizes: tuple[int, int, int]) -> dict[str, Any]:
    import numpy as np

    if cfg["device"] == "gpu":
        use_cuda()
    from privymed.hybrid.fusion import HybridDetector
    from privymed.onnx.runtime import OnnxDetector

    sets = load_sets(*sizes)
    t0 = time.perf_counter()
    model = OnnxDetector(
        model_dir=ROOT / "models/onnx" / MODEL,
        variant="fp32",
        threads=cfg["threads"],
        batch_size=cfg["batch"],
        max_batch_tokens=cfg.get("tokens"),
    )
    providers = model.runner.session.get_providers()
    det = HybridDetector(backend="onnx", model=model, batch_size=cfg["batch"], v2=V2)
    load_s = time.perf_counter() - t0
    for item in sets["short"][:WARMUP]:
        det.detect(item[0])
    out: dict[str, Any] = {"load_s": load_s}
    for name, items in sets.items():
        per_item: list[float] = []
        start = time.perf_counter()
        if cfg["batch"] == 1:
            for item in items:
                t = time.perf_counter()
                for text in item:
                    det.detect(text)
                per_item.append((time.perf_counter() - t) * 1000)
        else:
            flat = [text for item in items for text in item]
            for i in range(0, len(flat), cfg["chunk"]):
                det.detect_batch(flat[i : i + cfg["chunk"]])
        total = time.perf_counter() - start
        out[name] = {"items": len(items), "seconds": total, "per_hour": len(items) / total * 3600}
        if per_item:
            out[name]["p50_ms"] = float(np.percentile(per_item, 50))
            out[name]["p95_ms"] = float(np.percentile(per_item, 95))
    out["peak_mb"] = peak_bytes() / 1e6
    out["gpu_mb_at_end"] = gpu_memory_mb() if cfg["device"] == "gpu" else None
    out["torch_imported"] = "torch" in sys.modules
    out["session_providers"] = providers
    return out


# ------------------------------------------------------------------ report
def stat(values: list[float], digits: int) -> dict[str, Any]:
    return {
        "median": round(statistics.median(values), digits),
        "range": [round(min(values), digits), round(max(values), digits)],
    }


def summarise(rounds: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "load_s": stat([r["load_s"] for r in rounds], 2),
        "peak_host_mb": stat([r["peak_mb"] for r in rounds], 0),
        "session_providers": rounds[0]["session_providers"],
    }
    gpu = [r["gpu_mb_at_end"] for r in rounds if r["gpu_mb_at_end"] is not None]
    out["gpu_mb_at_end"] = stat(gpu, 0) if gpu else "NOT REPORTED by nvidia-smi"
    for name in ("short", "long", "csv"):
        rates = [r[name]["per_hour"] for r in rounds]
        part: dict[str, Any] = {"items": rounds[0][name]["items"], "per_hour": stat(rates, -2)}
        if "p50_ms" in rounds[0][name]:
            part["p50_ms"] = stat([r[name]["p50_ms"] for r in rounds], 1)
            part["p95_ms"] = stat([r[name]["p95_ms"] for r in rounds], 1)
        # EXTRAPOLATION, not a measurement: hours for 1,000,000 items at the measured rates.
        part["extrapolated_hours_per_million"] = {
            "median": round(1e6 / statistics.median(rates), 1),
            "range": [round(1e6 / max(rates), 1), round(1e6 / min(rates), 1)],
        }
        out[name] = part
    return out


def run_config(name: str, python: str, sizes: tuple[int, int, int]) -> dict[str, Any]:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    if not name.startswith("gpu"):
        env["CUDA_VISIBLE_DEVICES"] = ""
    cmd = [python, __file__, "--worker", name, "--sizes", *map(str, sizes)]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env, cwd=ROOT)  # fmt: skip
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr[-3000:])
        raise SystemExit(f"worker {name} failed")
    res: dict[str, Any] = json.loads(proc.stdout.strip().splitlines()[-1])
    want = "CUDAExecutionProvider" if name.startswith("gpu") else "CPUExecutionProvider"
    if res["torch_imported"] or res["session_providers"][0] != want:
        raise SystemExit(f"worker {name} did not run on {want}: {res['session_providers']}")
    return res


def note_stats(sets: dict[str, list[list[str]]]) -> dict[str, Any]:
    return {
        name: {
            "items": len(items),
            "texts_per_item": round(statistics.mean(len(i) for i in items), 2),
            "mean_chars_per_item": round(statistics.mean(sum(len(t) for t in i) for i in items)),
            "mean_words_per_item": round(
                statistics.mean(sum(len(t.split()) for t in i) for i in items)
            ),
        }
        for name, items in sets.items()
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--make-data", action="store_true")
    parser.add_argument("--make-csv-rows", type=int, help="write data/scale/wide_<N>.csv only")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--sizes", type=int, nargs=3, default=[1000, 200, 500],
                        metavar=("SHORT", "LONG", "CSV_ROWS"))  # fmt: skip
    parser.add_argument("--gpu-python", help="python.exe of a venv with onnxruntime-gpu")
    parser.add_argument("--model", help="ONNX export in models/onnx (default roberta_s7)")
    parser.add_argument("--v2", action="store_true", help="hybrid v2 mode (model v2.0)")
    parser.add_argument("--configs", help="comma-separated config names (default: all)")
    parser.add_argument("--out", default="phase1_benchmark.json", help="file in reports/eval/scale")
    parser.add_argument("--worker", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.model:  # workers are subprocesses: pass the choice through the environment
        os.environ["PRIVYMED_BENCH_MODEL"] = args.model
    if args.v2:
        os.environ["PRIVYMED_BENCH_V2"] = "1"
    global MODEL, V2
    MODEL = os.environ.get("PRIVYMED_BENCH_MODEL", MODEL)
    V2 = os.environ.get("PRIVYMED_BENCH_V2", "0") == "1"
    sizes = (args.sizes[0], args.sizes[1], args.sizes[2])
    if args.worker:
        cfg = next(c for c in CONFIGS if c["name"] == args.worker)
        print(json.dumps(worker(cfg, sizes)))
        return
    if args.make_csv_rows:
        from privymed.io import read_documents

        path = DATA / f"wide_{args.make_csv_rows}.csv"
        make_csv([d.text for d in read_documents(NOTES)], args.make_csv_rows, path)
        print(f"wrote {path.name} ({path.stat().st_size / 1e6:.0f} MB)")
        return
    if args.make_data:
        from privymed.io import read_documents

        DATA.mkdir(parents=True, exist_ok=True)
        t = time.perf_counter()
        make_notes()
        make_csv([d.text for d in read_documents(NOTES)])
        print(f"wrote {NOTES.name}, {CSV_PATH.name} in {time.perf_counter() - t:.0f} s")
        return

    import psutil

    from privymed.evaluation.runner import _git_state
    from privymed.release import RELEASE

    t = time.perf_counter()
    with CSV_PATH.open(encoding="utf-8", newline="") as fh:
        csv_rows = sum(1 for _ in csv.reader(fh)) - 1
    csv_read_s = time.perf_counter() - t
    configs = [c for c in CONFIGS if args.gpu_python or c["device"] == "cpu"]
    if args.configs:
        configs = [c for c in configs if c["name"] in args.configs.split(",")]
    python = {"cpu": sys.executable, "gpu": args.gpu_python or ""}
    rng = random.Random(ORDER_SEED)
    per_round: dict[str, list[dict[str, Any]]] = {c["name"]: [] for c in configs}
    orders = []
    for r in range(args.rounds):
        order = [c["name"] for c in configs]
        rng.shuffle(order)
        orders.append(order)
        for name in order:
            cfg = next(c for c in configs if c["name"] == name)
            res = run_config(name, python[cfg["device"]], sizes)
            per_round[name].append(res)
            print(f"round {r + 1} {name:<15} short {res['short']['per_hour']:9.0f}/h  "
                  f"long {res['long']['per_hour']:8.0f}/h  csv {res['csv']['per_hour']:8.0f} "
                  f"rows/h  peak {res['peak_mb']:5.0f} MB", flush=True)  # fmt: skip
    battery = psutil.sensors_battery()
    gpu_versions = None
    if args.gpu_python:
        gpu_versions = subprocess.run(
            [args.gpu_python, "-c", "import onnxruntime as o; print(o.__version__)"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()  # fmt: skip
    report = {
        "machine_label": LABEL,
        "release": RELEASE,
        "model_version": "2.0" if V2 else "1.2",  # the hybrid measured (v2 mode or not)
        "system": f"hybrid{' v2' if V2 else ''} ({MODEL} ONNX fp32 + rules)",
        "data": "synthetic: v1 generator, dev template families, seed 2027; never the test sets",
        "git": _git_state(ROOT),
        "rounds": args.rounds,
        "round_orders": orders,
        "sets": note_stats(load_sets(*sizes)),
        "csv_file": {
            "rows": csv_rows,
            "columns": 50,
            "free_text_columns": list(TEXT_COLUMNS),
            "mb": round(CSV_PATH.stat().st_size / 1e6, 1),
            "read_all_rows_s": round(csv_read_s, 2),
            "note": "only the free-text cells are detected; structured columns are not "
            "handled (NOT IMPLEMENTED, launch plan 3.5)",
        },
        "configs": {name: summarise(rounds) for name, rounds in per_round.items()},
        "extrapolation_note": "extrapolated_hours_per_million = 1e6 / measured rate. An "
        "EXTRAPOLATION: assumes the rate holds for a whole run (no thermal throttling, no I/O).",
        "environment": {
            "cpu": platform.processor(),
            "physical_cores": psutil.cpu_count(logical=False),
            "logical_cores": psutil.cpu_count(logical=True),
            "ram_gb": round(psutil.virtual_memory().total / 1e9, 1),
            "on_ac_power": battery.power_plugged if battery else None,
            "os": platform.platform(),
            "python": platform.python_version(),
            "onnxruntime_gpu": gpu_versions,
        },
    }
    out = ROOT / "reports/eval/scale" / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"report: {out.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()

"""Record the Phase 1 one-million-row proof run (PKLI plan) from its own outputs.

    uv run --no-sync python scripts/record_1m_run.py

Reads ``data/scale/wide_1000000.redacted.csv.report.json`` (written by privymed-batch), the
job log ``data/scale/phase1_1m_run.log`` (first and last timestamps: wall time including
model load) and both CSV files (rows counted again, sizes), and writes
reports/eval/scale/phase1_1m_run.json. Counts and timings only: no cell text.
"""

from __future__ import annotations

import csv
import json
import re
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/scale"
SRC = DATA / "wide_1000000.csv"
OUT = DATA / "wide_1000000.redacted.csv"
LOG = DATA / "phase1_1m_run.log"
STAMP = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),\d+ INFO ")


def rows(path: Path) -> int:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return sum(1 for _ in csv.reader(fh)) - 1


def main() -> None:
    report = json.loads(OUT.with_name(OUT.name + ".report.json").read_text(encoding="utf-8"))
    stamps = [
        datetime.fromisoformat(m.group(1))
        for line in LOG.read_text(encoding="utf-8", errors="replace").splitlines()
        if (m := STAMP.match(line))
    ]
    wall = (stamps[-1] - stamps[0]).total_seconds()
    record = {
        "what": "privymed-batch on a synthetic 1,000,000-row x 50-column CSV, 3 free-text "
        "columns detected by the hybrid (model v1.2) on CUDA; 47 columns kept",
        "machine_label": "laptop (RTX 4050 Laptop GPU, 6 GB), not a server",
        "command": "python -m privymed.batch --input data/scale/wide_1000000.csv --output "
        "data/scale/wide_1000000.redacted.csv --columns clinical_note,nurse_comment,"
        "discharge_advice --device cuda --batch 64 --chunk 2048",
        "rows_in": rows(SRC),
        "rows_out": rows(OUT),
        "input_mb": round(SRC.stat().st_size / 1e6, 1),
        "output_mb": round(OUT.stat().st_size / 1e6, 1),
        "log_first": stamps[0].isoformat(),
        "log_last": stamps[-1].isoformat(),
        "wall_seconds_log": round(wall),
        "rows_per_hour_wall": round(report["records"] / wall * 3600) if wall else None,
        "job_report": report,
    }
    dest = ROOT / "reports/eval/scale/phase1_1m_run.json"
    dest.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: v for k, v in record.items() if k != "job_report"}, indent=2))


if __name__ == "__main__":
    main()

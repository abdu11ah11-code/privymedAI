"""``privymed-batch``: redact large JSONL or CSV files in a stream (PKLI plan, Phase 1).

Usage::

    uv run --no-sync privymed-batch --input notes.jsonl --output out.jsonl
    uv run --no-sync privymed-batch --input table.csv --output out.csv --columns note,comment
    uv run --no-sync privymed-batch ... --resume          # continue a stopped job

* **Streaming, constant memory:** records are read ``--chunk`` at a time; each chunk is
  detected, redacted, appended to the output and recorded in a checkpoint before the next
  is read. Memory depends on the chunk size, not the file size.
* **Resume:** ``<output>.checkpoint.json`` holds the records done and the output's size.
  ``--resume`` checks the input is the same file (size and modification time), cuts the
  output back to the last finished chunk and continues. Output order = input order.
* **Workers:** ``--workers N`` processes on CPU, each with its own detector and
  ``cpu_count // N`` ONNX threads; a chunk is split between them and put back in order.
* **GPU:** ``--device cuda`` runs the model on CUDA (one worker is enough); it needs the
  separate GPU environment (``scripts/setup_gpu_env.ps1``) and otherwise warns and uses CPU.
* **Formats:** JSONL (one object per line; ``--text-field``, default ``text``) and CSV
  (UTF-8, with or without BOM, any line ending). CSV columns follow a policy: by default
  auto-detected (identifier columns redacted whole, free-text columns sent to the detector,
  the rest kept; ``privymed.batch_columns``), or ``--columns a,b`` (only those, as text), or
  ``--column-policy policy.yaml``. Excel is NOT IMPLEMENTED.
* **Modes:** label, mask, surrogate, and ``pseudonym``: keyed codes, the same value gets the
  same code across rows and files (``privymed.redaction.pseudonym``; key from
  ``PRIVYMED_PSEUDONYM_KEY`` or ``--key-file``, never written anywhere).
* **Report:** ``<output>.report.json``: counts, label totals and timings only.

Only counts are logged; no record text or detected value is ever logged or reported.
Research prototype for synthetic text; not a certified de-identification tool.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import time
from collections import Counter
from collections.abc import Iterator, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from privymed.batch_columns import SAMPLE_ROWS, cell_span, decide
from privymed.logging_utils import get_logger, setup_logging
from privymed.redaction.pseudonym import KEY_ENV, load_key
from privymed.schema import EntityType

log = get_logger(__name__)

CHECKPOINT_VERSION = 1
BOM = "﻿"

_worker: dict[str, Any] = {}  # per-process detector and redaction settings


# ------------------------------------------------------------------ detection worker
@dataclass(frozen=True)
class WorkerConfig:
    system: str
    mode: str
    indexed: bool
    seed: int | None
    threads: int | None
    batch: int
    device: str = "cpu"
    key: bytes | None = field(default=None, repr=False)  # pseudonym mode; never logged


def make_redact(cfg: WorkerConfig) -> Any:
    """(text, spans) -> (redacted text, counts per label), for the job's mode."""
    if cfg.mode == "pseudonym":
        from privymed.redaction.pseudonym import pseudonymise

        key = cfg.key
        assert key is not None
        return lambda text, spans: pseudonymise(text, spans, key)
    from privymed.redaction.engine import Redactor

    redactor = Redactor(cfg.mode, indexed=cfg.indexed, seed=cfg.seed)

    def redact(text: str, spans: Any) -> tuple[str, dict[str, int]]:
        result = redactor.redact(text, spans)
        return result.text, dict(result.counts)

    return redact


def build_detector(cfg: WorkerConfig) -> Any:
    if cfg.system == "regex":
        from privymed.detectors.regex import RegexDetector

        return RegexDetector()
    from privymed.detectors.transformer import selected_checkpoint
    from privymed.hybrid.fusion import HybridDetector
    from privymed.onnx.runtime import OnnxDetector

    model = OnnxDetector(
        Path("models/onnx") / selected_checkpoint("hybrid").name,
        "fp32",
        threads=cfg.threads,
        batch_size=cfg.batch,
        device=cfg.device,
    )
    return HybridDetector(backend="onnx", model=model, batch_size=cfg.batch)


def init_worker(cfg: WorkerConfig) -> None:
    _worker["detector"] = build_detector(cfg)
    _worker["redact"] = make_redact(cfg)


def redact_texts(texts: list[str]) -> list[tuple[str, dict[str, int]]]:
    """Detect and redact; empty texts pass through. Returns (redacted, counts) per text."""
    todo = [i for i, t in enumerate(texts) if t.strip()]
    spans = _worker["detector"].detect_batch([texts[i] for i in todo]) if todo else []
    out: list[tuple[str, dict[str, int]]] = [(t, {}) for t in texts]
    for i, doc_spans in zip(todo, spans, strict=True):
        out[i] = _worker["redact"](texts[i], doc_spans)
    return out


class Runner:
    """Runs ``redact_texts`` in this process (workers=1) or split over a process pool."""

    def __init__(self, cfg: WorkerConfig, workers: int) -> None:
        self.workers = workers
        self.pool: ProcessPoolExecutor | None = None
        if workers > 1:
            self.pool = ProcessPoolExecutor(workers, initializer=init_worker, initargs=(cfg,))
        else:
            init_worker(cfg)

    def __call__(self, texts: list[str]) -> list[tuple[str, dict[str, int]]]:
        if self.pool is None:
            return redact_texts(texts)
        size = -(-len(texts) // self.workers)  # ceiling division
        parts = [texts[i : i + size] for i in range(0, len(texts), size)]
        return [r for part in self.pool.map(redact_texts, parts) for r in part]

    def close(self) -> None:
        if self.pool is not None:
            self.pool.shutdown()


# ------------------------------------------------------------------ formats
class JsonlFormat:
    def __init__(self, text_fields: Sequence[str]) -> None:
        self.fields = list(text_fields)

    def records(self, path: Path) -> Iterator[Any]:
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            for line in fh:
                if line.strip():
                    yield json.loads(line)

    def header(self, path: Path) -> str:
        return ""

    def texts(self, record: Any) -> list[str]:
        return [str(record.get(f) or "") for f in self.fields]

    def write(self, record: Any, redacted: list[str], _cell: Any = None) -> str:
        out = dict(record)
        for f, value in zip(self.fields, redacted, strict=True):
            if f in out:
                out[f] = value
        return json.dumps(out, ensure_ascii=False) + "\n"


class CsvFormat:
    """CSV with a per-column policy (``privymed.batch_columns``): text / cell:<LABEL> / keep."""

    def __init__(self, columns: Sequence[str] | None, policy_file: str | None) -> None:
        self.columns = list(columns) if columns else None
        self.policy_file = policy_file
        self.names: list[str] = []
        self.policy: dict[str, str] = {}
        self.text_idx: list[int] = []
        self.cell_idx: list[tuple[int, EntityType]] = []
        self.bom = False

    def _open(self, path: Path) -> Any:
        return path.open("r", encoding="utf-8-sig", newline="")

    def header(self, path: Path) -> str:
        """Read the header and a sample of rows, decide the policy; returns the header line."""
        with path.open("rb") as fh:
            self.bom = fh.read(3) == BOM.encode("utf-8")
        with self._open(path) as fh:
            reader = csv.reader(fh)
            self.names = next(reader, [])
            sample = [row for _, row in zip(range(SAMPLE_ROWS), reader, strict=False)]
        self.policy = decide(self.names, sample, self.columns, self.policy_file)
        actions = [self.policy[n] for n in self.names]
        self.text_idx = [i for i, a in enumerate(actions) if a == "text"]
        self.cell_idx = [
            (i, EntityType(a[5:])) for i, a in enumerate(actions) if a.startswith("cell:")
        ]
        return (BOM if self.bom else "") + self._line(self.names)

    def records(self, path: Path) -> Iterator[Any]:
        with self._open(path) as fh:
            reader = csv.reader(fh)
            next(reader, None)
            yield from reader

    def texts(self, record: Any) -> list[str]:
        return [record[i] if i < len(record) else "" for i in self.text_idx]

    def write(self, record: Any, redacted: list[str], cell: Any = None) -> str:
        row = list(record)
        for i, value in zip(self.text_idx, redacted, strict=True):
            if i < len(row):
                row[i] = value
        for i, label in self.cell_idx:
            if i < len(row):
                row[i] = cell(row[i], label)
        return self._line(row)

    @staticmethod
    def _line(row: Sequence[str]) -> str:
        buf = io.StringIO()
        csv.writer(buf, lineterminator="\r\n").writerow(row)
        return buf.getvalue()


# ------------------------------------------------------------------ job
def fingerprint(path: Path) -> dict[str, int]:
    st = path.stat()
    return {"bytes": st.st_size, "mtime_ns": st.st_mtime_ns}


def chunks(it: Iterator[Any], size: int) -> Iterator[list[Any]]:
    chunk: list[Any] = []
    for item in it:
        chunk.append(item)
        if len(chunk) == size:
            yield chunk
            chunk = []
    if chunk:
        yield chunk


def _write_json(path: Path, data: dict[str, Any]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def run_job(args: argparse.Namespace) -> dict[str, Any]:
    src, dst = Path(args.input), Path(args.output)
    ckpt_path = dst.with_name(dst.name + ".checkpoint.json")
    fmt: JsonlFormat | CsvFormat
    if src.suffix.lower() == ".csv":
        columns = None if args.columns in (None, "auto") else args.columns.split(",")
        fmt = CsvFormat(columns, args.column_policy)
    else:
        fmt = JsonlFormat(args.text_field.split(","))

    done, labels, cells = 0, Counter[str](), 0
    if args.resume and ckpt_path.is_file():
        ckpt = json.loads(ckpt_path.read_text(encoding="utf-8"))
        if ckpt["input"] != fingerprint(src) or ckpt["version"] != CHECKPOINT_VERSION:
            raise SystemExit("the input changed since the checkpoint: start again without --resume")
        done, cells, labels = ckpt["records_done"], ckpt["cells"], Counter(ckpt["labels"])
        with dst.open("r+b") as fh:  # drop a chunk that was half written when the job stopped
            fh.truncate(ckpt["output_bytes"])
        fmt.header(src)  # same input, same policy
    elif dst.exists() and not args.overwrite:
        raise SystemExit(f"{dst} exists: pass --resume to continue it or --overwrite")
    else:
        dst.write_bytes(fmt.header(src).encode("utf-8"))

    log.info("batch job: %d records already done", done)
    key = load_key(args.key_file) if args.mode == "pseudonym" else None
    cfg = WorkerConfig(
        args.system, args.mode, args.indexed, args.seed, args.threads, args.batch, args.device, key
    )
    redact_local = make_redact(cfg)

    def cell(value: str, label: EntityType) -> str:
        new, counts = redact_local(value, cell_span(value, label))
        labels.update(counts)
        return str(new)

    runner = Runner(cfg, args.workers)
    t0, start_done, n_chunks = time.perf_counter(), done, 0
    try:
        records = fmt.records(src)
        for _ in range(done):
            next(records)
        for chunk in chunks(records, args.chunk):
            per_record = [fmt.texts(r) for r in chunk]
            flat = [t for texts in per_record for t in texts]
            results = iter(runner(flat))
            lines = []
            for record, texts in zip(chunk, per_record, strict=True):
                redacted = []
                for _text in texts:
                    new, counts = next(results)
                    redacted.append(new)
                    labels.update(counts)
                lines.append(fmt.write(record, redacted, cell))
            with dst.open("ab") as out_fh:
                out_fh.write("".join(lines).encode("utf-8"))
                out_fh.flush()
                os.fsync(out_fh.fileno())
            done, cells, n_chunks = done + len(chunk), cells + len(flat), n_chunks + 1
            _write_json(ckpt_path, {
                "version": CHECKPOINT_VERSION, "input": fingerprint(src),
                "records_done": done, "cells": cells, "labels": dict(labels),
                "output_bytes": dst.stat().st_size,
            })  # fmt: skip
            log.info("batch job: %d records done", done)
            if args.max_chunks and n_chunks >= args.max_chunks:
                return {"stopped_early": True, "records_done": done}
    finally:
        runner.close()
    seconds = time.perf_counter() - t0
    report = {
        "records": done,
        "cells_redacted": cells,
        "replacements_by_label": dict(sorted(labels.items())),
        "records_this_run": done - start_done,
        "seconds_this_run": round(seconds, 2),
        "records_per_hour_this_run": round((done - start_done) / seconds * 3600)
        if seconds
        else None,
        "system": args.system,
        "mode": args.mode,
        "workers": args.workers,
        "device": args.device,
    }
    if isinstance(fmt, CsvFormat):  # column names and actions only, never cell values
        report["column_policy"] = fmt.policy
        report["column_actions"] = dict(Counter(a.split(":")[0] for a in fmt.policy.values()))
    _write_json(dst.with_name(dst.name + ".report.json"), report)
    ckpt_path.unlink(missing_ok=True)
    log.info("batch job finished: %d records, %d cells", done, cells)
    return report


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Redact a JSONL or CSV file in a stream.")
    p.add_argument("--input", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--text-field", default="text", help="JSONL: comma-separated fields")
    p.add_argument(
        "--columns", help="CSV: comma-separated free-text columns (others kept), or auto"
    )
    p.add_argument("--column-policy", help="CSV: YAML file of column actions (see batch_columns)")
    p.add_argument("--system", default="hybrid", choices=["hybrid", "regex"])
    p.add_argument("--mode", default="label", choices=["label", "mask", "surrogate", "pseudonym"])
    p.add_argument("--key-file", help=f"pseudonym mode: key file (default: ${KEY_ENV})")
    p.add_argument("--indexed", action="store_true")
    p.add_argument("--seed", type=int, help="surrogate mode: fixed seed")
    p.add_argument("--device", default="cpu", choices=["cpu", "cuda"], help="hybrid model device")
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--threads", type=int, help="ONNX threads per worker")
    p.add_argument("--batch", type=int, default=8, help="windows per model call")
    p.add_argument("--chunk", type=int, default=512, help="records per checkpoint")
    p.add_argument("--resume", action="store_true")
    p.add_argument("--overwrite", action="store_true")
    p.add_argument("--max-chunks", type=int, help=argparse.SUPPRESS)  # tests: simulate a stop
    return p


def main(argv: Sequence[str] | None = None) -> None:
    args = parser().parse_args(argv)
    if args.threads is None and args.workers > 1:
        args.threads = max(1, (os.cpu_count() or 2) // 2 // args.workers)
    setup_logging("INFO")
    print(json.dumps(run_job(args), indent=2))


if __name__ == "__main__":
    main()

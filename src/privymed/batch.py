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
  (UTF-8, with or without BOM, any line ending) and Excel ``.xlsx`` (first sheet; needs the
  optional ``openpyxl``, group ``excel``). CSV and Excel columns follow a policy: by default
  auto-detected (identifier columns redacted whole, free-text columns sent to the detector,
  the rest kept; ``privymed.batch_columns``), or ``--columns a,b`` (only those, as text), or
  ``--column-policy policy.yaml``.
* **Modes:** label, mask, surrogate, and ``pseudonym``: keyed codes, the same value gets the
  same code across rows and files (``privymed.redaction.pseudonym``; key from
  ``PRIVYMED_PSEUDONYM_KEY`` or ``--key-file``, never written anywhere).
* **One patient, one set of values:** ``--patient-field mrn`` names the column with the patient
  number. In surrogate mode all of a patient's records then share the same invented values and
  the same date shift, so intervals between visits stay true. ``--shift-dates`` does the same
  for dates only, in label and pseudonym mode. Needs the key; the patient column itself always
  becomes a keyed code. A record without a patient number shares nothing with other records.
* **Systems:** ``hybrid`` (default) is model v2.0, 19 types, as on the server; ``hybrid_v1`` is
  model v1.2, 9 types; ``regex_v2`` and ``regex`` are the rules alone. A missing model stops
  the job: it never falls back to an older model without saying so.
* **Types left visible:** AGE, OCCUPATION and EMPLOYER, as in a new institute policy (owner
  decision 2026-12-17); ``--also-redact AGE,...`` hides them too. No type can be switched off.
* **Report:** ``<output>.report.json``: counts, label totals and timings only.

Only counts are logged; no record text or detected value is ever logged or reported.
Research prototype for synthetic text; not a certified de-identification tool.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import os
import time
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from privymed.batch_columns import SAMPLE_ROWS, cell_span, decide, looks_like_dates
from privymed.logging_utils import get_logger, setup_logging
from privymed.redaction.patient import patient_number, patient_secret
from privymed.redaction.pseudonym import KEY_ENV, code, load_key
from privymed.release import MODEL_VERSION, MODEL_VERSION_V1
from privymed.schema import OFF_BY_DEFAULT, EntityType

log = get_logger(__name__)

CHECKPOINT_VERSION = 4
# System -> (entry in configs/selected_models.yaml or None, detection model version)
SYSTEMS: dict[str, tuple[str | None, str]] = {
    "hybrid": ("hybrid_v2", MODEL_VERSION),
    "hybrid_v1": ("hybrid", MODEL_VERSION_V1),
    "regex_v2": (None, MODEL_VERSION),
    "regex": (None, MODEL_VERSION_V1),
}
csv.field_size_limit(2**31 - 1)  # long notes in one cell (the default limit is 131,072)
BOM = "﻿"

_worker: dict[str, Any] = {}  # per-process detector and redaction settings


# ------------------------------------------------------------------ detection worker
@dataclass(frozen=True)
class WorkerConfig:
    """What each worker process needs to build its detector and redact (picklable)."""

    system: str
    mode: str
    indexed: bool
    seed: int | None
    threads: int | None
    batch: int
    device: str = "cpu"
    key: bytes | None = field(default=None, repr=False)  # pseudonym mode; never logged
    max_batch_tokens: int | None = None
    visible: frozenset[EntityType] = OFF_BY_DEFAULT  # detected but not redacted
    shift_dates: bool = False
    day_first: bool | None = None


@dataclass(frozen=True)
class Redacted:
    """One redacted text: counts only besides the text itself."""

    text: str
    counts: dict[str, int] = field(default_factory=dict)  # replacements per label
    dates_shifted: int = 0


def make_redact(cfg: WorkerConfig) -> Any:
    """(text, spans, patient secret or None) -> ``Redacted``, for the job's mode."""
    from privymed.redaction.engine import Redactor
    from privymed.redaction.pseudonym import apply_codes

    codes = cfg.mode == "pseudonym"
    redactor = Redactor(
        "label" if codes else cfg.mode,
        indexed=cfg.indexed and not codes,
        seed=cfg.seed,
        shift_dates=cfg.shift_dates,
        day_first=cfg.day_first,
    )

    def redact(text: str, spans: Any, secret: bytes | None = None) -> Redacted:
        result = redactor.redact(text, spans, secret)
        shifted = sum(
            r.label is EntityType.DATE and r.method == "surrogate" for r in result.replacements
        )
        new = result.text
        if codes:
            assert cfg.key is not None
            new = apply_codes(text, result, cfg.key)
        return Redacted(new, dict(result.counts), shifted)

    return redact


def model_dir(system: str) -> Path | None:
    """The ONNX export a system needs (None for the rules-only systems)."""
    from privymed.detectors.transformer import selected_checkpoint

    kind = SYSTEMS[system][0]
    return None if kind is None else Path("models/onnx") / selected_checkpoint(kind).name


def check_model(system: str) -> None:
    """Fail before any output is written, instead of redacting with an older model."""
    from privymed.config import find_repo_root

    path = model_dir(system)
    if path is not None and not (find_repo_root() / path / "model.fp32.onnx").is_file():
        raise SystemExit(
            f"no model for --system {system}: {path / 'model.fp32.onnx'} is missing. Fetch it "
            "with scripts/fetch_model.py (docs/DEPLOY.md)"
        )


def build_detector(cfg: WorkerConfig) -> Any:
    """The detector for ``cfg.system``: the rules alone, or the hybrid on the ONNX model."""
    if cfg.system == "regex":
        from privymed.detectors.regex import RegexDetector

        return RegexDetector()
    if cfg.system == "regex_v2":
        from privymed.detectors.regex_v2 import RegexV2Detector

        return RegexV2Detector()
    from privymed.hybrid.fusion import HybridDetector
    from privymed.onnx.runtime import OnnxDetector

    path = model_dir(cfg.system)
    assert path is not None
    model = OnnxDetector(
        path,
        "fp32",
        threads=cfg.threads,
        batch_size=cfg.batch,
        device=cfg.device,
        max_batch_tokens=cfg.max_batch_tokens,
    )
    return HybridDetector(
        backend="onnx", model=model, batch_size=cfg.batch, v2=cfg.system == "hybrid"
    )


def init_worker(cfg: WorkerConfig) -> None:
    """Set up this process's detector, redaction function and visible types."""
    _worker["detector"] = build_detector(cfg)
    _worker["redact"] = make_redact(cfg)
    _worker["visible"] = cfg.visible


def redact_texts(items: list[tuple[str, bytes | None]]) -> list[Redacted]:
    """Detect and redact (text, patient secret) pairs; empty texts pass through."""
    texts = [t for t, _ in items]
    todo = [i for i, t in enumerate(texts) if t.strip()]
    spans = _worker["detector"].detect_batch([texts[i] for i in todo]) if todo else []
    out = [Redacted(t) for t in texts]
    for i, doc_spans in zip(todo, spans, strict=True):
        hidden = [s for s in doc_spans if s.label not in _worker["visible"]]
        out[i] = _worker["redact"](texts[i], hidden, items[i][1])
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

    def __call__(self, items: list[tuple[str, bytes | None]]) -> list[Redacted]:
        if self.pool is None or not items:
            return redact_texts(items)
        size = -(-len(items) // self.workers)  # ceiling division
        parts = [items[i : i + size] for i in range(0, len(items), size)]
        return [r for part in self.pool.map(redact_texts, parts) for r in part]

    def close(self) -> None:
        if self.pool is not None:
            self.pool.shutdown()


# ------------------------------------------------------------------ formats
def refuse_copied_dates(copied: dict[str, list[str]]) -> None:
    """A real date copied beside a shifted one gives away the patient's shift."""
    dates = sorted(name for name, sample in copied.items() if looks_like_dates(sample))
    if dates:
        raise SystemExit(
            f"fields {dates} look like dates and would be copied unchanged next to shifted "
            "dates, which reveals the shift: redact them too (cell:DATE in --column-policy) or "
            "remove them from the input"
        )


class JsonlFormat:
    """One JSON object per line; the named text fields are redacted, the rest kept."""

    def __init__(self, text_fields: Sequence[str], patient: str | None = None) -> None:
        self.fields = list(text_fields)
        self.patient = patient
        if patient in self.fields:
            raise SystemExit("--patient-field cannot also be a text field")

    def records(self, path: Path) -> Iterator[Any]:
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            for n, line in enumerate(fh, 1):
                if line.strip():
                    record = json.loads(line)
                    if not isinstance(record, dict):
                        raise SystemExit(f"JSONL line {n} is not an object")
                    yield record

    def header(self, path: Path) -> str:
        if self.patient is not None:
            copied: dict[str, list[str]] = {}
            for _, record in zip(range(SAMPLE_ROWS), self.records(path), strict=False):
                for name, value in record.items():
                    if name not in self.fields and isinstance(value, str):
                        copied.setdefault(name, []).append(value)
            refuse_copied_dates(copied)
        return ""

    def patient_value(self, record: Any) -> Any:
        value = record.get(self.patient)
        if isinstance(value, dict | list):
            raise SystemExit("the patient field holds a list or an object, not a number or text")
        return value

    def set_patient(self, record: Any, new: str) -> Any:
        return {**record, self.patient: new} if self.patient in record else record

    def texts(self, record: Any) -> list[str]:
        out = []
        for f in self.fields:
            value = record.get(f)
            if value is not None and not isinstance(value, str):  # fail, never copy unchecked
                raise SystemExit(f"JSONL field {f!r} holds a {type(value).__name__}, not text")
            out.append(value or "")
        return out

    def write(self, record: Any, redacted: list[str], _cell: Any = None) -> str:
        out = dict(record)
        for f, value in zip(self.fields, redacted, strict=True):
            if f in out:
                out[f] = value
        return json.dumps(out, ensure_ascii=False) + "\n"


class CsvFormat:
    """CSV with a per-column policy (``privymed.batch_columns``): text / cell:<LABEL> / keep."""

    def __init__(
        self,
        columns: Sequence[str] | None,
        policy_file: str | None,
        patient: str | None = None,
    ) -> None:
        self.patient = patient
        self.patient_idx = -1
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
        self._decide(sample)
        return (BOM if self.bom else "") + self._line(self.names)

    def _decide(self, sample: list[list[str]]) -> None:
        dupes = sorted({n for n in self.names if self.names.count(n) > 1})
        if dupes:
            raise SystemExit(f"duplicate column names in the header: {dupes}")
        self.policy = decide(self.names, sample, self.columns, self.policy_file)
        if self.patient is not None:
            if self.patient not in self.names:
                raise SystemExit(f"--patient-field {self.patient!r} is not in the header")
            self.patient_idx = self.names.index(self.patient)
            self.policy[self.patient] = "patient code"  # whatever the policy says: never copied
        actions = [self.policy[n] for n in self.names]
        if self.patient is not None:
            refuse_copied_dates(
                {
                    n: [row[i] for row in sample if i < len(row)]
                    for i, n in enumerate(self.names)
                    if actions[i] == "keep"
                }
            )
        self.text_idx = [i for i, a in enumerate(actions) if a == "text"]
        self.cell_idx = [
            (i, EntityType(a[5:])) for i, a in enumerate(actions) if a.startswith("cell:")
        ]

    def records(self, path: Path) -> Iterator[Any]:
        with self._open(path) as fh:
            reader = csv.reader(fh)
            next(reader, None)
            yield from reader

    def patient_value(self, record: Any) -> Any:
        return record[self.patient_idx] if self.patient_idx < len(record) else None

    def set_patient(self, record: Any, new: str) -> Any:
        row = list(record)
        if self.patient_idx < len(row):
            row[self.patient_idx] = new
        return row

    def _text_positions(self, record: Any) -> list[int]:
        """Text columns, plus any cells past the header (a ragged row): never copied unchecked."""
        return self.text_idx + list(range(len(self.names), len(record)))

    def texts(self, record: Any) -> list[str]:
        return [record[i] if i < len(record) else "" for i in self._text_positions(record)]

    def write(self, record: Any, redacted: list[str], cell: Any = None) -> str:
        row = list(record)
        for i, value in zip(self._text_positions(record), redacted, strict=True):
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


class XlsxFormat(CsvFormat):
    """Excel (.xlsx), first sheet, first row = header, same column policy as CSV.

    Needs the optional ``openpyxl`` (``excel`` dependency group). Rows are read in streaming
    mode. An .xlsx file cannot be appended to, so redacted rows go to ``<output>.part.jsonl``
    (checkpointed like any job) and the workbook is written from it when the job finishes.
    Values keep their type when JSON has it (text, numbers, booleans); dates and times in
    kept columns become ISO text. Formulas are read as their last saved value."""

    @staticmethod
    def _rows(path: Path) -> Iterator[list[Any]]:
        try:
            from openpyxl import load_workbook
        except ImportError:
            raise SystemExit("Excel needs openpyxl: uv sync --group excel") from None
        wb = load_workbook(path, read_only=True, data_only=True)
        try:
            for row in wb.worksheets[0].iter_rows(values_only=True):
                if any(v is not None for v in row):  # skip empty rows
                    yield [_plain(v) for v in row]
        finally:
            wb.close()

    def header(self, path: Path) -> str:
        rows = self._rows(path)
        self.names = [str(v) for v in next(rows, [])]
        sample = [[_text(v) for v in r] for _, r in zip(range(SAMPLE_ROWS), rows, strict=False)]
        self._decide(sample)
        return json.dumps(self.names, ensure_ascii=False) + "\n"

    def records(self, path: Path) -> Iterator[Any]:
        rows = self._rows(path)
        next(rows, None)
        yield from rows

    def texts(self, record: Any) -> list[str]:
        return [_text(record[i]) if i < len(record) else "" for i in self._text_positions(record)]

    def write(self, record: Any, redacted: list[str], cell: Any = None) -> str:
        row = list(record)
        for i, value in zip(self._text_positions(record), redacted, strict=True):
            if i < len(row) and isinstance(row[i], str):  # numbers and booleans keep their type
                row[i] = value
        for i, label in self.cell_idx:
            if i < len(row) and row[i] is not None:
                row[i] = cell(_text(row[i]), label)
        return json.dumps(row, ensure_ascii=False) + "\n"

    @staticmethod
    def finish(part: Path, dst: Path) -> None:
        """Write the workbook from the part file. Text that starts with "=" stays text (not a
        formula); characters Excel cannot store (control characters) are removed."""
        from openpyxl import Workbook
        from openpyxl.cell import WriteOnlyCell
        from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

        wb = Workbook(write_only=True)
        ws = wb.create_sheet()

        def cell(value: Any) -> Any:
            if not isinstance(value, str):
                return value
            c = WriteOnlyCell(ws, value=ILLEGAL_CHARACTERS_RE.sub("", value))
            c.data_type = "s"
            return c

        with part.open(encoding="utf-8") as fh:
            for line in fh:
                ws.append([cell(v) for v in json.loads(line)])
        tmp = dst.with_name(dst.name + ".tmp.xlsx")
        wb.save(tmp)
        tmp.replace(dst)


def _plain(value: Any) -> Any:
    """A cell value JSON can hold: dates and times become ISO text."""
    if value is None or isinstance(value, str | int | float | bool):
        return value
    if isinstance(value, dt.datetime) and value.time() == dt.time():
        value = value.date()  # Excel stores a plain date as midnight
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def _text(value: Any) -> str:
    return "" if value is None else str(value)


# ------------------------------------------------------------------ job
def settings_fingerprint(args: argparse.Namespace, policy: Any, key: bytes | None) -> str:
    """What must not change between a stopped job and its resume. The key enters only as a
    keyed hash of a fixed string, which does not reveal it."""
    import hashlib
    import hmac

    parts = {
        "system": args.system, "mode": args.mode, "indexed": args.indexed, "seed": args.seed,
        "text_field": args.text_field, "policy": policy,
        "model_version": SYSTEMS[args.system][1],
        "visible": sorted(t.value for t in visible_types(args.also_redact)),
        "patient_field": args.patient_field, "shift_dates": args.shift_dates,
        "date_order": args.date_order,
        "key": hmac.new(key, b"privymed-checkpoint", hashlib.sha256).hexdigest() if key else None,
    }  # fmt: skip
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def visible_types(also_redact: str | None) -> frozenset[EntityType]:
    """The types left visible: the off-by-default ones, minus ``--also-redact``."""
    asked = {t.strip().upper() for t in (also_redact or "").split(",") if t.strip()}
    unknown = asked - {t.value for t in OFF_BY_DEFAULT}
    if unknown:
        raise SystemExit(
            f"--also-redact: {sorted(unknown)} not in {sorted(OFF_BY_DEFAULT)} "
            "(every other type is always redacted)"
        )
    return frozenset(t for t in OFF_BY_DEFAULT if t.value not in asked)


def check_patient_options(args: argparse.Namespace) -> None:
    """Refuse combinations that would not do what they seem to."""
    if args.shift_dates and args.mode not in ("label", "pseudonym"):
        raise SystemExit(
            "--shift-dates is for label and pseudonym mode (surrogate mode shifts dates already; "
            "a mask cannot)"
        )
    if args.shift_dates and not args.patient_field:
        raise SystemExit("--shift-dates needs the patient of each record (one shift each)")
    if args.patient_field and args.mode != "surrogate" and not args.shift_dates:
        raise SystemExit("naming the patient needs --mode surrogate or --shift-dates")
    if args.patient_field and args.seed is not None:
        raise SystemExit("--patient-field uses the key, not --seed")
    if args.date_order != "auto" and args.mode != "surrogate" and not args.shift_dates:
        raise SystemExit("--date-order only matters when dates are shifted")


def fingerprint(path: Path) -> dict[str, int]:
    """Size and modification time: how a resume tells that the input is the same file."""
    st = path.stat()
    return {"bytes": st.st_size, "mtime_ns": st.st_mtime_ns}


def chunks(it: Iterator[Any], size: int) -> Iterator[list[Any]]:
    """Lists of ``size`` items in order; the last one holds what is left."""
    chunk: list[Any] = []
    for item in it:
        chunk.append(item)
        if len(chunk) == size:
            yield chunk
            chunk = []
    if chunk:
        yield chunk


def _write_json(path: Path, data: dict[str, Any]) -> None:
    """Write JSON through a temporary file, so a stop never leaves half a checkpoint."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def run_job(args: argparse.Namespace) -> dict[str, Any]:
    """Redact one input file chunk by chunk, with checkpoints; returns the report.

    The report holds counts, label totals and timings only, never text.
    """
    check_patient_options(args)
    src, final = Path(args.input), Path(args.output)
    ckpt_path = final.with_name(final.name + ".checkpoint.json")
    columns = None if args.columns in (None, "auto") else args.columns.split(",")
    fmt: JsonlFormat | CsvFormat
    if src.suffix.lower() == ".xlsx":
        if final.suffix.lower() != ".xlsx":
            raise SystemExit("Excel input needs an .xlsx output")
        fmt = XlsxFormat(columns, args.column_policy, args.patient_field)
    elif src.suffix.lower() == ".csv":
        fmt = CsvFormat(columns, args.column_policy, args.patient_field)
    else:
        fmt = JsonlFormat(args.text_field.split(","), args.patient_field)
    # Excel output is written at the end from a part file; other formats are appended to.
    dst = final.with_name(final.name + ".part.jsonl") if isinstance(fmt, XlsxFormat) else final

    check_model(args.system)
    visible = visible_types(args.also_redact)
    needs_key = args.mode == "pseudonym" or args.patient_field
    key = load_key(args.key_file) if needs_key else None
    done, labels, cells, shifted, no_patient = 0, Counter[str](), 0, 0, 0
    if args.resume and ckpt_path.is_file():
        ckpt = json.loads(ckpt_path.read_text(encoding="utf-8"))
        if ckpt["input"] != fingerprint(src) or ckpt["version"] != CHECKPOINT_VERSION:
            raise SystemExit("the input changed since the checkpoint: start again without --resume")
        header = fmt.header(src)  # same input, same policy
        policy = getattr(fmt, "policy", None)
        if ckpt["settings"] != settings_fingerprint(args, policy, key):
            raise SystemExit(
                "the job settings (mode, system, columns, policy or key) differ from the stopped "
                "job: resume with the same settings, or start again without --resume"
            )
        if not dst.exists():
            raise SystemExit(f"{dst} is missing: start again without --resume")
        done, cells, labels = ckpt["records_done"], ckpt["cells"], Counter(ckpt["labels"])
        shifted, no_patient = ckpt["dates_shifted"], ckpt["records_without_patient"]
        with dst.open("r+b") as fh:  # drop a chunk that was half written when the job stopped
            fh.truncate(ckpt["output_bytes"])
    elif (final.exists() or dst.exists()) and not args.overwrite:
        raise SystemExit(f"{final} exists: pass --resume to continue it or --overwrite")
    else:
        header = fmt.header(src)
        dst.write_bytes(header.encode("utf-8"))
    settings = settings_fingerprint(args, getattr(fmt, "policy", None), key)

    log.info("batch job: %d records already done", done)
    cfg = WorkerConfig(
        args.system,
        args.mode,
        args.indexed,
        args.seed,
        args.threads,
        args.batch,
        args.device,
        key,
        args.max_batch_tokens,
        visible,
        args.shift_dates,
        {"auto": None, "dmy": True, "mdy": False}[args.date_order],
    )
    redact_local = make_redact(cfg)

    def cell_writer(secret: bytes | None) -> Callable[[str, EntityType], str]:
        def cell(value: str, label: EntityType) -> str:
            nonlocal shifted
            new: Redacted = redact_local(value, cell_span(value, label), secret)
            labels.update(new.counts)
            shifted += new.dates_shifted
            return new.text

        return cell

    def open_patient(record: Any) -> tuple[Any, bytes | None]:
        """The record with its patient number replaced by a code, and the patient's secret."""
        nonlocal no_patient
        if not args.patient_field:
            return record, None
        assert key is not None
        number = patient_number(fmt.patient_value(record))
        if not number:
            no_patient += 1
            return record, None
        labels[EntityType.ID.value] += 1
        return fmt.set_patient(record, code(key, EntityType.ID, number)), patient_secret(
            key, number
        )

    runner = Runner(cfg, args.workers)
    t0, start_done, n_chunks = time.perf_counter(), done, 0
    try:
        records = fmt.records(src)
        for _ in range(done):
            next(records)
        for chunk in chunks(records, args.chunk):
            opened = [open_patient(r) for r in chunk]
            per_record = [fmt.texts(r) for r, _ in opened]
            flat = [
                (t, secret)
                for texts, (_, secret) in zip(per_record, opened, strict=True)
                for t in texts
            ]
            results = iter(runner(flat))
            lines = []
            for (record, secret), texts in zip(opened, per_record, strict=True):
                redacted = []
                for _text in texts:
                    new = next(results)
                    redacted.append(new.text)
                    labels.update(new.counts)
                    shifted += new.dates_shifted
                lines.append(fmt.write(record, redacted, cell_writer(secret)))
            with dst.open("ab") as out_fh:
                out_fh.write("".join(lines).encode("utf-8"))
                out_fh.flush()
                os.fsync(out_fh.fileno())
            done, cells, n_chunks = done + len(chunk), cells + len(flat), n_chunks + 1
            _write_json(ckpt_path, {
                "version": CHECKPOINT_VERSION, "input": fingerprint(src), "settings": settings,
                "records_done": done, "cells": cells, "labels": dict(labels),
                "output_bytes": dst.stat().st_size,
                "dates_shifted": shifted, "records_without_patient": no_patient,
            })  # fmt: skip
            log.info("batch job: %d records done", done)
            if args.max_chunks and n_chunks >= args.max_chunks:
                return {"stopped_early": True, "records_done": done}
    finally:
        runner.close()
    seconds = time.perf_counter() - t0
    report = {
        "records": done,
        "text_cells_checked": cells,
        "replacements_by_label": dict(sorted(labels.items())),
        "records_this_run": done - start_done,
        "seconds_this_run": round(seconds, 2),
        "records_per_hour_this_run": round((done - start_done) / seconds * 3600)
        if seconds
        else None,
        "system": args.system,
        "model_version": SYSTEMS[args.system][1],
        "types_left_visible": sorted(t.value for t in visible),
        "mode": args.mode,
        "workers": args.workers,
        "device": args.device,
    }
    if args.patient_field:
        report["patient_field"] = args.patient_field
        report["records_without_patient"] = no_patient
        report["date_order"] = args.date_order
    if args.patient_field or args.mode == "surrogate":
        dates = labels[EntityType.DATE.value]
        report["dates"] = {"shifted": shifted, "not_shifted_labelled": dates - shifted}
    if isinstance(fmt, CsvFormat):  # column names and actions only, never cell values
        report["column_policy"] = fmt.policy
        report["column_actions"] = dict(Counter(a.split(":")[0] for a in fmt.policy.values()))
    if isinstance(fmt, XlsxFormat):
        fmt.finish(dst, final)
    _write_json(final.with_name(final.name + ".report.json"), report)
    ckpt_path.unlink(missing_ok=True)
    if isinstance(fmt, XlsxFormat):
        dst.unlink()  # only after the checkpoint is gone, so a crash never strands a resume
    log.info("batch job finished: %d records, %d cells", done, cells)
    return report


def parser() -> argparse.ArgumentParser:
    """Command-line options of ``privymed-batch``."""
    p = argparse.ArgumentParser(description="Redact a JSONL or CSV file in a stream.")
    p.add_argument("--input", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--text-field", default="text", help="JSONL: comma-separated fields")
    p.add_argument(
        "--columns", help="CSV: comma-separated free-text columns (others kept), or auto"
    )
    p.add_argument("--column-policy", help="CSV: YAML file of column actions (see batch_columns)")
    p.add_argument("--system", default="hybrid", choices=sorted(SYSTEMS))
    p.add_argument(
        "--also-redact",
        help="comma-separated types that are left visible by default: AGE, OCCUPATION, EMPLOYER",
    )
    p.add_argument("--mode", default="label", choices=["label", "mask", "surrogate", "pseudonym"])
    p.add_argument("--key-file", help=f"pseudonym mode: key file (default: ${KEY_ENV})")
    p.add_argument("--indexed", action="store_true")
    p.add_argument(
        "--patient-field",
        help="column or JSONL field with the patient number: one patient, one set of values",
    )
    p.add_argument(
        "--shift-dates",
        action="store_true",
        help="label and pseudonym mode: move each patient's dates by one secret number of days",
    )
    p.add_argument(
        "--date-order",
        default="auto",
        choices=["auto", "dmy", "mdy"],
        help="numeric dates: day first or month first (auto: decided per text)",
    )
    p.add_argument("--seed", type=int, help="surrogate mode: fixed seed")
    p.add_argument("--device", default="cpu", choices=["cpu", "cuda"], help="hybrid model device")
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--threads", type=int, help="ONNX threads per worker")
    p.add_argument("--batch", type=int, default=8, help="windows per model call")
    p.add_argument(
        "--max-batch-tokens", type=int, help="cap on padded tokens per model call (long notes)"
    )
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

"""``privymed-pilot``: measure PrivyMed on a hospital's own notes (PKLI P4, launch plan 3.8).

Runs on the hospital's machine; nothing is sent anywhere. Steps (docs/pilot/VALIDATION_KIT.md)::

    privymed-pilot import    --work W --notes FOLDER_OR_JSONL
    privymed-pilot annotate  --work W --annotator sana            # local page, from scratch
    privymed-pilot agreement --work W --a sana --b bilal
    privymed-pilot adjudicate --work W --a sana --b bilal         # writes annotator "final"
    privymed-pilot split     --work W --annotator final           # dev/ and heldout/
    privymed-pilot evaluate  --work W --part dev
    privymed-pilot annotate  --work W --annotator nida --assist hybrid   # reviewer effort
    privymed-pilot evaluate  --work W --part heldout --final      # runs once

What the design protects:

* **The gold is made without PrivyMed.** Annotators start from an unmarked note. Work that
  started from PrivyMed's own output (``--assist``, for timing) is stored apart and can never
  become gold.
* **The held-out part is measured once.** ``split`` records its SHA-256; ``evaluate`` refuses a
  changed file and refuses a second held-out run.
* **Reports hold counts only.** No note text, detected value or file name is printed, logged or
  written to a report. The annotation files hold offsets and labels, not text.

The page listens on 127.0.0.1 only and has no sign-in: use it on a machine the hospital controls.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import random
import re
import statistics
import threading
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from privymed import batch
from privymed.data_generation.dataset import sha256_file
from privymed.data_generation.ood_review import span_problem
from privymed.evaluation.metrics import evaluate, leak_chars
from privymed.io import read_documents, write_documents
from privymed.logging_utils import setup_logging
from privymed.release import RELEASE
from privymed.schema import Document, EntityType, Span

PARTS = ("dev", "heldout")
FINAL = "final"  # the annotator name adjudication writes
NAMES = (EntityType.PATIENT, EntityType.STAFF)
# Targets of docs/pilot/PILOT_PROPOSAL.md; agree them with the hospital before the pilot.
MAX_MISSED, MAX_OVER = 0.02, 0.05
_ANNOTATOR = re.compile(r"[a-z0-9_-]{1,32}")


# ------------------------------------------------------------------ files
def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(path)


def _notes_path(work: Path) -> Path:
    return work / "all" / "notes.jsonl"


def _annotator(name: str) -> str:
    if not _ANNOTATOR.fullmatch(name):
        raise SystemExit("annotator names use a-z, 0-9, - and _ only (at most 32)")
    return name


def _annotations_path(work: Path, name: str, assisted: bool = False) -> Path:
    folder = work / "dev" / "assisted" if assisted else work / "all" / "annotations"
    return folder / f"{_annotator(name)}.json"


def _load_annotations(work: Path, name: str) -> dict[str, dict[str, Any]]:
    path = _annotations_path(work, name)
    if not path.is_file():
        raise SystemExit(f"no annotations by {name!r}")
    return json.loads(path.read_text(encoding="utf-8"))["notes"]  # type: ignore[no-any-return]


def _spans(rows: Sequence[Sequence[Any]]) -> tuple[Span, ...]:
    return tuple(Span(start=int(s), end=int(e), label=EntityType(t)) for s, e, t in rows)


def import_notes(work: Path, source: Path) -> dict[str, int]:
    """Notes get neutral ids in a random order: a file name can itself hold a name or an MRN."""
    if _notes_path(work).exists():
        raise SystemExit(f"{work} already holds notes: use a new --work folder")
    if source.is_dir():
        files = sorted(source.glob("*.txt"))
        raw = []
        for n, f in enumerate(files, 1):
            try:
                raw.append(f.read_bytes().decode("utf-8-sig"))
            except UnicodeDecodeError:
                raise SystemExit(f"note file {n} (by name order) is not UTF-8 text") from None
    else:
        raw = []
        for n, line in enumerate(source.read_text(encoding="utf-8-sig").splitlines(), 1):
            if line.strip():
                record = json.loads(line)
                if not isinstance(record, dict) or not isinstance(record.get("text"), str):
                    raise SystemExit(f"line {n} has no text field")
                raw.append(record["text"])
    unique = list(dict.fromkeys(t for t in raw if t.strip()))
    if not unique:
        raise SystemExit("no notes found (.txt files in a folder, or JSONL with a text field)")
    random.SystemRandom().shuffle(unique)
    docs = [Document(doc_id=f"note-{i:04d}", text=t) for i, t in enumerate(unique, 1)]
    write_documents(_notes_path(work), docs)
    return {"notes": len(docs), "empty_or_duplicate_skipped": len(raw) - len(docs)}


# ------------------------------------------------------------------ annotation page
class Annotations:
    """One annotator's marks on a set of notes; every save rewrites the file atomically."""

    def __init__(
        self,
        docs: Sequence[Document],
        path: Path,
        start: Mapping[str, Sequence[Sequence[Any]]] | None = None,
        flags: Mapping[str, Sequence[Sequence[Any]]] | None = None,
        assisted_by: str | None = None,
    ) -> None:
        self.docs = {d.doc_id: d for d in docs}
        self.path, self.start, self.flags = path, start or {}, flags or {}
        self.assisted_by = assisted_by
        self.notes: dict[str, dict[str, Any]] = {}
        if path.is_file():
            saved = json.loads(path.read_text(encoding="utf-8"))
            if saved.get("assisted_by") != assisted_by:
                raise SystemExit("this annotator already worked in another mode: use another name")
            self.notes = saved["notes"]
        self.lock = threading.Lock()

    def view(self, doc_id: str) -> dict[str, Any]:
        """A note for the page: its text and the saved spans, or the starting spans and flags."""
        saved = self.notes.get(doc_id)
        return {
            "doc_id": doc_id,
            "text": self.docs[doc_id].text,
            "spans": saved["spans"] if saved else list(self.start.get(doc_id, [])),
            "flags": [] if saved else list(self.flags.get(doc_id, [])),
            "saved": saved is not None,
        }

    def save(self, doc_id: str, spans: Sequence[Sequence[Any]], seconds: float) -> None:
        """Check and store a note's ``(start, end, label)`` spans and add the time spent on it.

        Raises ValueError for a span that does not fit the text.
        """
        doc = self.docs[doc_id]
        for s, e, _ in spans:
            problem = span_problem(doc.text, int(s), int(e))
            if problem:
                raise ValueError(problem)
        checked = Document(doc_id=doc_id, text=doc.text, spans=_spans(spans)).spans
        with self.lock:
            before = self.notes.get(doc_id, {}).get("seconds", 0.0)
            note = {
                "spans": [[s.start, s.end, s.label.value] for s in checked],
                "seconds": round(before + max(0.0, seconds), 1),
            }
            notes = {**self.notes, doc_id: note}
            _write_json(self.path, {"assisted_by": self.assisted_by, "notes": notes})
            self.notes = notes  # memory changes only after a successful write


def create_app(store: Annotations, title: str) -> Any:
    from fastapi import FastAPI, HTTPException
    from fastapi.responses import FileResponse
    from starlette.middleware.trustedhost import TrustedHostMiddleware

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    # Another website must not be able to read the notes through a rebound DNS name.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    here = Path(__file__).parent
    no_store = {"Cache-Control": "no-store"}

    @app.get("/")
    def index() -> Any:
        return FileResponse(here / "pilot_ui.html", media_type="text/html", headers=no_store)

    @app.get("/review_core.mjs")
    def core() -> Any:
        path = here / "data_generation" / "review_core.mjs"
        return FileResponse(path, media_type="text/javascript", headers=no_store)

    @app.get("/api/state")
    def state() -> dict[str, Any]:
        return {
            "title": title,
            "labels": [t.value for t in EntityType],
            "order": list(store.docs),
            "done": sorted(store.notes),
        }

    @app.get("/api/note/{doc_id}")
    def get_note(doc_id: str) -> Any:
        from fastapi.responses import JSONResponse

        if doc_id not in store.docs:
            raise HTTPException(404, "unknown note")
        return JSONResponse(store.view(doc_id), headers=no_store)

    @app.post("/api/note/{doc_id}")
    def save_note(doc_id: str, body: dict[str, Any]) -> dict[str, Any]:
        if doc_id not in store.docs:
            raise HTTPException(404, "unknown note")
        try:
            store.save(doc_id, body["spans"], float(body.get("seconds", 0)))
        except (ValueError, TypeError, KeyError) as exc:  # the message could quote the note
            raise HTTPException(422, f"not saved: {type(exc).__name__}") from None
        return {"done": sorted(store.notes)}

    return app


def _serve(store: Annotations, title: str, port: int) -> None:
    import uvicorn

    print(f"Open http://127.0.0.1:{port}/  (Ctrl+C to stop; every note is saved as you go)")
    uvicorn.run(create_app(store, title), host="127.0.0.1", port=port, access_log=False,
                log_level="warning")  # fmt: skip


# ------------------------------------------------------------------ agreement and adjudication
Row = tuple[int, int, str]


def _pair(work: Path, a: str, b: str) -> list[tuple[Document, set[Row], set[Row]]]:
    first, second = _load_annotations(work, a), _load_annotations(work, b)
    return [
        (
            d,
            {(s, e, t) for s, e, t in first[d.doc_id]["spans"]},
            {(s, e, t) for s, e, t in second[d.doc_id]["spans"]},
        )
        for d in read_documents(_notes_path(work))
        if d.doc_id in first and d.doc_id in second
    ]


def agreement(work: Path, a: str, b: str) -> dict[str, Any]:
    """How far two annotators agree, before anyone adjudicates (strict F1 is symmetric)."""
    pairs = _pair(work, a, b)
    if not pairs:
        raise SystemExit("no note is annotated by both")

    def chars(rows: set[Row]) -> set[int]:
        return {i for s, e, _ in rows for i in range(s, e)}

    def f1(both: int, n_a: int, n_b: int) -> float | None:
        return round(2 * both / (n_a + n_b), 4) if n_a + n_b else None

    per_type = {}
    for t in EntityType:
        ra = [{r for r in x if r[2] == t.value} for _, x, _ in pairs]
        rb = [{r for r in y if r[2] == t.value} for _, _, y in pairs]
        n_a, n_b = sum(map(len, ra)), sum(map(len, rb))
        if n_a + n_b:
            both = sum(len(x & y) for x, y in zip(ra, rb, strict=True))
            per_type[t.value] = {"a": n_a, "b": n_b, "same": both, "f1": f1(both, n_a, n_b)}
    char_a, char_b = [chars(x) for _, x, _ in pairs], [chars(y) for _, _, y in pairs]
    return {
        "notes": len(pairs),
        "same_span_and_type_f1": f1(
            sum(len(x & y) for _, x, y in pairs),
            sum(len(x) for _, x, _ in pairs),
            sum(len(y) for _, _, y in pairs),
        ),
        "identifier_characters_f1": f1(
            sum(len(x & y) for x, y in zip(char_a, char_b, strict=True)),
            sum(map(len, char_a)),
            sum(map(len, char_b)),
        ),
        "per_type": per_type,
    }


def adjudication(work: Path, a: str, b: str) -> Annotations:
    """Start from what both marked; every mark only one of them made is an open question."""
    pairs = _pair(work, a, b)
    if not pairs:
        raise SystemExit("no note is annotated by both")
    return Annotations(
        [d for d, _, _ in pairs],
        _annotations_path(work, FINAL),
        start={d.doc_id: sorted(x & y) for d, x, y in pairs},
        flags={d.doc_id: sorted(x ^ y) for d, x, y in pairs},
    )


# ------------------------------------------------------------------ split
def split(work: Path, annotator: str, dev_share: float = 0.5) -> dict[str, Any]:
    """Shuffle the annotated notes once into ``dev/`` and ``heldout/`` gold; record their SHA-256.

    Every note must be annotated by ``annotator``; a second split is refused.
    """
    if (work / "split.json").exists():
        raise SystemExit("already split: the held-out part must not be drawn twice")
    if not 0 < dev_share < 1:
        raise SystemExit("--dev-share must be between 0 and 1")
    notes = _load_annotations(work, annotator)
    docs = read_documents(_notes_path(work))
    missing = sum(d.doc_id not in notes for d in docs)
    if missing:
        raise SystemExit(f"{missing} of {len(docs)} notes are not annotated by {annotator!r} yet")
    if len(docs) < 2:
        raise SystemExit("at least two notes are needed")
    gold = [d.with_spans(_spans(notes[d.doc_id]["spans"])) for d in docs]
    random.SystemRandom().shuffle(gold)
    n_dev = min(len(gold) - 1, max(1, round(len(gold) * dev_share)))
    parts = {"dev": gold[:n_dev], "heldout": gold[n_dev:]}
    info: dict[str, Any] = {"created": _now(), "annotator": annotator, "parts": {}}
    for part, part_docs in parts.items():
        path = work / part / "gold.jsonl"
        write_documents(path, sorted(part_docs, key=lambda d: d.doc_id))
        info["parts"][part] = {
            "notes": len(part_docs),
            "spans": sum(len(d.spans) for d in part_docs),
            "sha256": sha256_file(path),
        }
    # Kept here because "all" is locked away afterwards. Adjudication time is not hand marking.
    info["by_hand"] = {
        path.stem: _median_minutes(_load_annotations(work, path.stem), parts["dev"])
        for path in sorted((work / "all" / "annotations").glob("*.json"))
        if path.stem != FINAL
    }
    _write_json(work / "split.json", info)
    return info


def _median_minutes(
    notes: Mapping[str, Mapping[str, Any]], docs: Sequence[Document]
) -> dict[str, Any]:
    seconds = [notes[d.doc_id]["seconds"] for d in docs if d.doc_id in notes]
    minutes = round(statistics.median(seconds) / 60, 2) if seconds else None
    return {"notes": len(seconds), "median_minutes": minutes}


def _now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


# ------------------------------------------------------------------ evaluation
Predict = Callable[[list[str]], list[list[Span]]]


def _predictor(system: str) -> Predict:
    batch.check_model(system)
    detector = batch.build_detector(batch.WorkerConfig(system, "label", False, None, None, 8))
    return detector.detect_batch  # type: ignore[no-any-return]


def _model_sha(system: str) -> str | None:
    from privymed.config import find_repo_root

    path = batch.model_dir(system)
    if path is None:
        return None
    record = find_repo_root() / path / "privymed_onnx_record.json"
    data = json.loads(record.read_text(encoding="utf-8")) if record.is_file() else {}
    return data.get("files", {}).get("model.fp32.onnx", {}).get("sha256")  # type: ignore[no-any-return]


def _ci(part: Sequence[int], whole: Sequence[int]) -> list[float] | None:
    """95% bootstrap interval of sum(part) / sum(whole), resampling notes."""
    p, w = np.array(part), np.array(whole)
    idx = np.random.default_rng(0).integers(0, len(p), size=(2000, len(p)))
    totals = w[idx].sum(axis=1)
    if not totals.all() or not p.any():  # resampling zeros would claim certainty
        return None
    low, high = np.percentile(p[idx].sum(axis=1) / totals, [2.5, 97.5])
    return [round(float(low), 4), round(float(high), 4)]


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def score(
    docs: Sequence[Document], preds: Sequence[Sequence[Span]], visible: frozenset[EntityType]
) -> dict[str, Any]:
    """Counts for the types that are redacted: what stayed visible, what was hidden for nothing."""
    gold = [d.with_spans(s for s in d.spans if s.label not in visible) for d in docs]
    hidden = [[s for s in p if s.label not in visible] for p in preds]
    missed, total, extra, redacted = [], [], [], []
    for d, p in zip(gold, hidden, strict=True):
        m, t = leak_chars(d.spans, p)
        covered = {i for s in p for i in range(s.start, s.end)}
        identifiers = {i for s in d.spans for i in range(s.start, s.end)}
        missed.append(m)
        total.append(t)
        extra.append(len(covered - identifiers))
        redacted.append(len(covered))
    per_type: dict[str, dict[str, Any]] = {}
    for label in EntityType:
        rows = [
            (leak_chars([s], p), s)
            for d, p in zip(gold, hidden, strict=True)
            for s in d.spans
            if s.label is label
        ]
        if rows:
            m, t = sum(r[0][0] for r in rows), sum(r[0][1] for r in rows)
            per_type[label.value] = {
                "identifiers": len(rows),
                "fully_visible": sum(r[0][0] == r[0][1] for r in rows),
                "partly_visible": sum(0 < r[0][0] < r[0][1] for r in rows),
                "characters": t,
                "characters_visible": m,
                "visible_rate": _rate(m, t),
            }
    names = [s for s in NAMES if s.value in per_type]
    strict = evaluate(gold, {d.doc_id: p for d, p in zip(gold, hidden, strict=True)})
    missed_rate, over_rate = _rate(sum(missed), sum(total)), _rate(sum(extra), sum(redacted))
    return {
        "notes": len(docs),
        "notes_with_anything_visible": sum(m > 0 for m in missed),
        "identifier_characters": sum(total),
        "characters_visible": sum(missed),
        "missed_rate": missed_rate,
        "missed_rate_ci95": _ci(missed, total),
        "names_missed_rate": _rate(
            sum(per_type[n.value]["characters_visible"] for n in names),
            sum(per_type[n.value]["characters"] for n in names),
        ),
        "redacted_characters": sum(redacted),
        "redacted_but_not_identifier": sum(extra),
        "over_redaction_rate": over_rate,
        "over_redaction_rate_ci95": _ci(extra, redacted),
        "strict": strict.micro("strict").as_dict(),
        "meets_target": {
            "missed": missed_rate is not None and sum(missed) <= MAX_MISSED * sum(total),
            "over_redaction": over_rate is not None and sum(extra) <= MAX_OVER * sum(redacted),
        },
        "per_type": per_type,
    }


def evaluate_part(
    work: Path,
    part: str,
    systems: Sequence[str],
    final: bool = False,
    also_redact: str | None = None,
    predictor: Callable[[str], Predict] = _predictor,
) -> dict[str, Any]:
    split_path = work / "split.json"
    if not split_path.is_file():
        raise SystemExit("run privymed-pilot split first")
    out = work / part / "report.json"
    if part == "heldout":
        if not final:
            raise SystemExit("the held-out part is measured once, at the end: add --final to do it")
        if out.exists():
            raise SystemExit("the held-out part has already been measured; it runs once")
    info = json.loads(split_path.read_text(encoding="utf-8"))
    gold_path = work / part / "gold.jsonl"
    if not gold_path.is_file():
        raise SystemExit(f"{part}/gold.jsonl is not here: bring the {part} folder back first")
    if sha256_file(gold_path) != info["parts"][part]["sha256"]:
        raise SystemExit(f"{part}/gold.jsonl changed since the split: not measured")
    visible = batch.visible_types(also_redact)
    predictors = {s: predictor(s) for s in systems}  # every model loads before any result exists
    docs = read_documents(gold_path)
    results, errors = {}, []
    for system, predict in predictors.items():
        preds = predict([d.text for d in docs])
        results[system] = {
            "model_version": batch.SYSTEMS[system][1],
            "model_sha256": _model_sha(system),
            **score(docs, preds, visible),
        }
        errors += _errors(system, docs, preds, visible)
    report = {
        "part": part,
        "created": _now(),
        "release": RELEASE,
        "gold_sha256": info["parts"][part]["sha256"],
        "types_left_visible": sorted(t.value for t in visible),
        "targets": {"missed_rate_max": MAX_MISSED, "over_redaction_rate_max": MAX_OVER},
        "effort": _effort(work, info, docs) if part == "dev" else None,
        "systems": results,
    }
    _write_json(out, report)
    (work / part / "report.md").write_text(to_markdown(report), encoding="utf-8", newline="\n")
    if part == "dev":  # where to look; offsets only. Never written for the held-out part.
        with (work / part / "errors.csv").open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(["system", "note", "start", "end", "type", "problem"])
            writer.writerows(errors)
    return report


def _errors(
    system: str,
    docs: Sequence[Document],
    preds: Sequence[Sequence[Span]],
    visible: frozenset[EntityType],
) -> list[tuple[Any, ...]]:
    rows: list[tuple[Any, ...]] = []
    for d, p in zip(docs, preds, strict=True):
        hidden = [s for s in p if s.label not in visible]
        gold = [s for s in d.spans if s.label not in visible]
        for s in gold:
            m, t = leak_chars([s], hidden)
            if m:
                problem = "visible" if m == t else "partly visible"
                rows.append((system, d.doc_id, s.start, s.end, s.label.value, problem))
        for s in hidden:
            if not any(s.overlaps(g) for g in gold):
                rows.append((system, d.doc_id, s.start, s.end, s.label.value, "not an identifier"))
    return rows


def _effort(work: Path, info: Mapping[str, Any], docs: Sequence[Document]) -> dict[str, Any]:
    """Median minutes per dev note: marking by hand, and checking PrivyMed's output."""
    assisted = {
        path.stem: _median_minutes(json.loads(path.read_text(encoding="utf-8"))["notes"], docs)
        for path in sorted((work / "dev" / "assisted").glob("*.json"))
    }
    return {"by_hand": info["by_hand"], "with_privymed": assisted}


# ------------------------------------------------------------------ report
def _pct(rate: float | None) -> str:
    return "n/a" if rate is None else f"{100 * rate:.1f}%"


def _pct_ci(rate: float | None, ci: Sequence[float] | None) -> str:
    return _pct(rate) + (f" ({_pct(ci[0])} to {_pct(ci[1])})" if ci else "")


def to_markdown(report: Mapping[str, Any]) -> str:
    heldout = report["part"] == "heldout"
    lines = [
        f"# PrivyMed validation report: {'held-out' if heldout else 'development'} notes",
        "",
        f"Release {report['release']}, measured {report['created']}. Counts only: this report "
        "holds no note text.",
        "",
        "This is the pilot's result: the held-out notes were measured once."
        if heldout
        else "Development notes are used to find and fix errors, so these numbers flatter the "
        "system. They are not the pilot's result.",
        "",
        "PrivyMed is a research prototype, not a certified de-identification tool. "
        "De-identification is not anonymisation, and a person must review every output.",
        "",
        f"Left visible on purpose: {', '.join(report['types_left_visible']) or 'nothing'}.",
    ]
    targets = report["targets"]
    for system, r in report["systems"].items():
        met = r["meets_target"]
        lines += [
            "",
            f"## {system} (detection model v{r['model_version']})",
            "",
            "| Measure | Result (95% interval) | Target | Met |",
            "|---|---|---|---|",
            f"| Identifier characters left visible | {r['characters_visible']} of "
            f"{r['identifier_characters']}, "
            f"{_pct_ci(r['missed_rate'], r['missed_rate_ci95'])} | at most "
            f"{_pct(targets['missed_rate_max'])} | {'yes' if met['missed'] else 'no'} |",
            f"| Redacted text that was not an identifier | {r['redacted_but_not_identifier']} of "
            f"{r['redacted_characters']} characters, "
            f"{_pct_ci(r['over_redaction_rate'], r['over_redaction_rate_ci95'])} | at most "
            f"{_pct(targets['over_redaction_rate_max'])} | "
            f"{'yes' if met['over_redaction'] else 'no'} |",
            f"| Names left visible (characters) | {_pct(r['names_missed_rate'])} | | |",
            f"| Notes with anything left visible | {r['notes_with_anything_visible']} of "
            f"{r['notes']} | | |",
            f"| Exact match (strict F1) | {r['strict']['f1']:.3f} | | |",
            "",
            "| Type | Identifiers | Fully visible | Partly visible | Characters visible |",
            "|---|---:|---:|---:|---:|",
        ]
        lines += [
            f"| {t} | {v['identifiers']} | {v['fully_visible']} | {v['partly_visible']} | "
            f"{v['characters_visible']} of {v['characters']} ({_pct(v['visible_rate'])}) |"
            for t, v in r["per_type"].items()
        ]
    effort = report["effort"]
    if effort is not None:
        lines += ["", "## Effort, median minutes per note", ""]
        for how, people in (
            ("Marking by hand", effort["by_hand"]),
            ("Checking PrivyMed's output", effort["with_privymed"]),
        ):
            timed = [
                f"{v['median_minutes']} ({name}, {v['notes']} notes)"
                for name, v in people.items()
                if v["notes"]
            ]
            lines.append(f"- {how}: {', '.join(timed) or 'NOT MEASURED'}")
    lines += ["", "A type with few identifiers gives an uncertain rate: read its counts first.", ""]
    return "\n".join(lines)


# ------------------------------------------------------------------ command line
def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Measure PrivyMed on a hospital's own notes.")
    sub = p.add_subparsers(dest="command", required=True)

    def add(name: str, text: str) -> argparse.ArgumentParser:
        c = sub.add_parser(name, help=text)
        c.add_argument("--work", type=Path, required=True, help="the pilot's folder")
        return c

    add("import", "copy the notes in").add_argument("--notes", type=Path, required=True)
    c = add("annotate", "mark identifiers in a local page")
    c.add_argument("--annotator", required=True)
    c.add_argument("--assist", choices=sorted(batch.SYSTEMS), help="start from PrivyMed's output")
    c.add_argument("--port", type=int, default=8770)
    for name, text in (("agreement", "compare two annotators"),
                       ("adjudicate", "settle their differences")):  # fmt: skip
        c = add(name, text)
        c.add_argument("--a", required=True)
        c.add_argument("--b", required=True)
        if name == "adjudicate":
            c.add_argument("--port", type=int, default=8770)
    c = add("split", "draw the development and held-out parts")
    c.add_argument("--annotator", default=FINAL)
    c.add_argument("--dev-share", type=float, default=0.5)
    c = add("evaluate", "measure and write the report")
    c.add_argument("--part", choices=PARTS, required=True)
    c.add_argument("--system", default="hybrid", help="one or more, comma-separated")
    c.add_argument("--also-redact", help="types left visible by default to redact and score")
    c.add_argument("--final", action="store_true", help="needed for the held-out part")
    return p


def _annotate(args: argparse.Namespace) -> None:
    if args.assist is None:
        if args.annotator == FINAL:
            raise SystemExit(f"{FINAL!r} is written by adjudicate: use another name")
        docs = read_documents(_notes_path(args.work))
        store = Annotations(docs, _annotations_path(args.work, args.annotator))
        _serve(store, f"Annotation: {args.annotator}", args.port)
        return
    gold = args.work / "dev" / "gold.jsonl"
    if not gold.is_file():
        raise SystemExit("--assist runs on the development part only: split first")
    docs = [d.with_spans(()) for d in read_documents(gold)]
    visible = batch.visible_types(None)
    preds = _predictor(args.assist)([d.text for d in docs])
    start = {
        d.doc_id: [[s.start, s.end, s.label.value] for s in p if s.label not in visible]
        for d, p in zip(docs, preds, strict=True)
    }
    path = _annotations_path(args.work, args.annotator, assisted=True)
    store = Annotations(docs, path, start=start, assisted_by=args.assist)
    _serve(store, f"Checking PrivyMed's output: {args.annotator}", args.port)


def main(argv: Sequence[str] | None = None) -> None:
    args = parser().parse_args(argv)
    setup_logging("WARNING")
    try:
        if args.command == "import":
            print(json.dumps(import_notes(args.work, args.notes), indent=2))
        elif args.command == "annotate":
            _annotate(args)
        elif args.command == "agreement":
            result = agreement(args.work, args.a, args.b)
            _write_json(args.work / "agreement.json", result)
            print(json.dumps(result, indent=2))
        elif args.command == "adjudicate":
            store = adjudication(args.work, args.a, args.b)
            _serve(store, f"Settle differences: {args.a} and {args.b}", args.port)
        elif args.command == "split":
            print(json.dumps(split(args.work, args.annotator, args.dev_share), indent=2))
            print("Now move the folders 'heldout' and 'all' to a place PrivyMed staff cannot open.")
        else:
            systems = args.system.split(",")
            unknown = set(systems) - set(batch.SYSTEMS)
            if unknown:
                raise SystemExit(f"unknown system {sorted(unknown)}: use {sorted(batch.SYSTEMS)}")
            evaluate_part(args.work, args.part, systems, args.final, args.also_redact)
            print(f"report: {args.work / args.part / 'report.md'}")
    except (ValueError, KeyError) as exc:  # a validation message can quote the note
        raise SystemExit(f"stopped: {type(exc).__name__} in the pilot files") from None


if __name__ == "__main__":
    main()

"""Owner review of the test-OOD drafts, then freezing (Milestone 2b).

Usage::

    uv run privymed-review flags     # candidate spans for review (patterns, partial names, systems)
    uv run privymed-review serve     # local review UI on http://127.0.0.1:8765
    uv run privymed-review status    # progress (counts only)
    uv run privymed-review freeze    # write test_ood.jsonl + data/manifests/ood_v1.json + report

Review protocol (see ``ood.py`` for why the gold starts from planted values):

* **Blind sample first.** ``BLIND_N`` notes, chosen by a fixed seed, are shown with no labels
  and no flags; the reviewer marks every PII span from scratch. Comparing these with the
  final gold measures how much a careful reviewer misses (and how anchored the main review
  could be).
* **Full review.** Every note is shown with the planted gold spans and the flagged
  candidates. Every flag must be accepted or dismissed before the note can be saved; spans
  can be relabelled, removed or added by selecting text. A note can be rejected (unrealistic,
  broken), with a reason.
* Flags come from detector-independent patterns, from words of planted names appearing
  elsewhere (Qwen often re-uses "Mrs. Khan"), and from the regex and hybrid systems. The
  systems are used only to *propose* candidates; whether a candidate is PII is decided by the
  reviewer against ``docs/ANNOTATION_GUIDE.md``. All systems were pre-registered before
  test-OOD was generated, so nothing is tuned on these outputs.

The reviewed set becomes ``data/synthetic/ood_v1/test_ood.jsonl``; its manifest makes the
evaluator's test guard refuse it until the final evaluation (Milestone 8).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import random
import re
import threading
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from privymed.config import find_repo_root
from privymed.data_generation.dataset import sha256_file
from privymed.io import read_documents, write_documents
from privymed.logging_utils import get_logger, setup_logging
from privymed.schema import Document, EntityType, Span

log = get_logger(__name__)
E = EntityType
OOD_DIR = Path("data/synthetic/ood_v1")
DRAFT = OOD_DIR / "draft.jsonl"
FLAGS = OOD_DIR / "flags.jsonl"
REVIEW = OOD_DIR / "review.jsonl"
FINAL = OOD_DIR / "test_ood.jsonl"
MANIFEST = Path("data/manifests/ood_v1.json")
REPORT = Path("reports/data/ood_v1_review.json")
BLIND_N = 20
BLIND_SEED = 4242
TITLES = {"dr", "prof", "mr", "mrs", "ms", "miss", "sister", "nurse", "patient"}

_MONTH = (r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|"
          r"Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)")  # fmt: skip
PATTERNS: list[tuple[EntityType, re.Pattern[str]]] = [
    (E.EMAIL, re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    (
        E.DATE,
        re.compile(
            rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH}\.?(?:,?\s+\d{{2,4}})?\b"
            rf"|\b{_MONTH}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s+\d{{4}})?\b"
            r"|\b\d{1,4}[/.-]\d{1,2}[/.-]\d{2,4}\b",
            re.IGNORECASE,
        ),
    ),
    (E.PHONE, re.compile(r"(?<!\w)(?:\+|00)?\(?\d[\d ().-]{7,}\d\b")),
    (E.ID, re.compile(r"\b(?=[A-Z0-9/-]*\d)[A-Z0-9][A-Z0-9/-]{4,}\b")),
    (E.STAFF, re.compile(r"\b(?:Dr|Prof|Sister|Nurse)\.?\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?")),
    (E.PATIENT, re.compile(r"\b(?:Mr|Mrs|Ms|Miss)\.?\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?")),
]


# ------------------------------------------------------------------ flags
def _strip_title(text: str, start: int, end: int) -> tuple[int, int]:
    m = re.match(r"(?i)(?:dr|prof|sister|nurse|mr|mrs|ms|miss)\.?\s+", text[start:end])
    return (start + m.end(), end) if m else (start, end)


def candidate_flags(doc: Document, systems: dict[str, list[Span]]) -> list[dict[str, Any]]:
    """Candidate spans outside the gold, with a suggested label and the reasons."""
    text = doc.text
    gold = list(doc.spans)
    found: list[tuple[int, int, EntityType, str]] = []
    for g in gold:  # words of planted names used elsewhere ("Mrs. Khan", "Ayesha")
        if g.label not in (E.PATIENT, E.STAFF):
            continue
        for word in re.findall(r"[^\W\d_]{2,}", text[g.start : g.end]):
            if word.casefold() in TITLES:
                continue
            for m in re.finditer(rf"(?<!\w){re.escape(word)}(?!\w)", text, re.IGNORECASE):
                found.append((m.start(), m.end(), g.label, "name word"))
    for label, pattern in PATTERNS:
        for m in pattern.finditer(text):
            s, e = _strip_title(text, m.start(), m.end())
            found.append((s, e, label, "pattern"))
    for name, spans in systems.items():
        for sp in spans:
            found.append((sp.start, sp.end, sp.label, name))
    out: list[dict[str, Any]] = []
    for s, e, label, reason in sorted(found, key=lambda f: (f[0], -(f[1] - f[0]))):
        while s < e and text[s].isspace():
            s += 1
        while e > s and text[e - 1] in " \t\n.,;:":
            e -= 1
        if e <= s or any(s < g.end and g.start < e for g in gold):
            continue
        merged = next((f for f in out if s < f["end"] and f["start"] < e), None)
        if merged:
            merged["start"], merged["end"] = min(merged["start"], s), max(merged["end"], e)
            merged["reasons"] = sorted(set(merged["reasons"]) | {reason})
        else:
            out.append({"start": s, "end": e, "label": label.value, "reasons": [reason]})
    return out


def compute_flags(root: Path) -> dict[str, int]:
    from privymed.detectors.regex import RegexDetector
    from privymed.hybrid.fusion import HybridDetector

    docs = read_documents(root / DRAFT)
    regex = RegexDetector()
    hybrid = HybridDetector(backend="onnx")
    hyb = hybrid.detect_batch([d.text for d in docs])
    lines = []
    counts: Counter[str] = Counter()
    for doc, h in zip(docs, hyb, strict=True):
        flags = candidate_flags(doc, {"regex": regex.detect(doc.text), "model": h})
        for f in flags:
            counts.update(f["reasons"])
        lines.append(json.dumps({"doc_id": doc.doc_id, "flags": flags}))
    _atomic_write(root / FLAGS, "\n".join(lines) + "\n")
    counts["docs"] = len(docs)
    counts["flags"] = sum(len(json.loads(x)["flags"]) for x in lines)
    return dict(counts)


# ------------------------------------------------------------------ review state
def blind_ids(doc_ids: Sequence[str]) -> list[str]:
    return sorted(random.Random(BLIND_SEED).sample(sorted(doc_ids), min(BLIND_N, len(doc_ids))))


class ReviewStore:
    """review.jsonl: one record per reviewed note; written atomically after every save."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.docs = {d.doc_id: d for d in read_documents(root / DRAFT)}
        self.order = sorted(self.docs)
        self.flags: dict[str, list[dict[str, Any]]] = {}
        if (root / FLAGS).is_file():
            for line in (root / FLAGS).read_text(encoding="utf-8").splitlines():
                rec = json.loads(line)
                self.flags[rec["doc_id"]] = rec["flags"]
        self.blind = blind_ids(self.order)
        self.records: dict[str, dict[str, Any]] = {}
        if (root / REVIEW).is_file():
            for line in (root / REVIEW).read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rec = json.loads(line)
                    self.records[rec["doc_id"]] = rec
        self.lock = threading.Lock()

    def save(self, doc_id: str, update: dict[str, Any]) -> dict[str, Any]:
        doc = self.docs[doc_id]
        rec = dict(self.records.get(doc_id, {"doc_id": doc_id}))
        if "blind_spans" in update:
            rec["blind_spans"] = _checked(doc, update["blind_spans"])
            rec["blind_seconds"] = float(update.get("seconds", 0))
        if "status" in update:
            if update["status"] not in ("accepted", "rejected"):
                raise ValueError("status must be accepted or rejected")
            rec["status"] = update["status"]
            rec["reason"] = str(update.get("reason", ""))[:200]
            rec["spans"] = _checked(doc, update.get("spans", []))
            rec["flag_decisions"] = update.get("flag_decisions", {})
            rec["seconds"] = float(update.get("seconds", 0))
        rec["updated"] = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
        with self.lock:
            self.records[doc_id] = rec
            body = "\n".join(json.dumps(self.records[k]) for k in self.order if k in self.records)
            _atomic_write(self.root / REVIEW, body + "\n")
        return rec

    def status(self) -> dict[str, int]:
        return {
            "docs": len(self.order),
            "blind_total": len(self.blind),
            "blind_done": sum("blind_spans" in self.records.get(i, {}) for i in self.blind),
            "reviewed": sum("status" in r for r in self.records.values()),
            "rejected": sum(r.get("status") == "rejected" for r in self.records.values()),
        }


def _checked(doc: Document, spans: Sequence[Sequence[Any]]) -> list[list[Any]]:
    """Validate reviewer spans with the gold invariants (bounds, no overlap, trimmed)."""
    parsed = [
        Span(start=int(s), end=int(e), label=EntityType(lab), source="reviewed")
        for s, e, lab in spans
    ]
    Document(doc_id=doc.doc_id, text=doc.text, spans=tuple(parsed))  # raises if invalid
    return [[s.start, s.end, s.label.value] for s in sorted(parsed, key=lambda s: s.start)]


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8", newline="\n")
    tmp.replace(path)


# ------------------------------------------------------------------ server
def create_app(root: Path) -> Any:
    from fastapi import FastAPI, HTTPException
    from fastapi.responses import FileResponse

    store = ReviewStore(root)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    page = Path(__file__).with_name("review_ui.html")

    @app.get("/")
    def index() -> Any:
        return FileResponse(page)

    @app.get("/api/state")
    def state() -> dict[str, Any]:
        return {"order": store.order, "blind": store.blind, "status": store.status(),
                "records": {k: {x: v.get(x) for x in ("status", "blind_spans")}
                            for k, v in store.records.items()}}  # fmt: skip

    @app.get("/api/doc/{doc_id}")
    def get_doc(doc_id: str) -> dict[str, Any]:
        if doc_id not in store.docs:
            raise HTTPException(404, "unknown document")
        d = store.docs[doc_id]
        return {
            "doc_id": doc_id,
            "text": d.text,
            "style": d.metadata.get("style"),
            "planted": [[s.start, s.end, s.label.value] for s in d.spans],
            "flags": store.flags.get(doc_id, []),
            "record": store.records.get(doc_id),
            "blind": doc_id in store.blind,
        }

    @app.post("/api/doc/{doc_id}")
    def save_doc(doc_id: str, body: dict[str, Any]) -> dict[str, Any]:
        if doc_id not in store.docs:
            raise HTTPException(404, "unknown document")
        try:
            store.save(doc_id, body)
        except (ValueError, TypeError) as exc:
            raise HTTPException(422, f"invalid spans: {type(exc).__name__}") from None
        return {"ok": True, "status": store.status()}

    return app


# ------------------------------------------------------------------ agreement + freeze
def _prf(pred: set[tuple[Any, ...]], gold: set[tuple[Any, ...]]) -> dict[str, float]:
    tp = len(pred & gold)
    p = tp / len(pred) if pred else 0.0
    r = tp / len(gold) if gold else 0.0
    f1 = round(2 * p * r / (p + r), 4) if p + r else 0.0
    return {"tp": tp, "pred": len(pred), "gold": len(gold),
            "precision": round(p, 4), "recall": round(r, 4), "f1": f1}  # fmt: skip


def review_report(store: ReviewStore) -> dict[str, Any]:
    accepted = [k for k in store.order if store.records.get(k, {}).get("status") == "accepted"]
    planted_kept = planted_removed = added = 0
    flag_reasons: Counter[str] = Counter()
    flag_accepted: Counter[str] = Counter()
    for k in accepted:
        rec = store.records[k]
        final = {tuple(s) for s in rec["spans"]}
        planted = {(s.start, s.end, s.label.value) for s in store.docs[k].spans}
        planted_kept += len(final & planted)
        planted_removed += len(planted - final)
        added += len(final - planted)
        for i, f in enumerate(store.flags.get(k, [])):
            decision = rec.get("flag_decisions", {}).get(str(i))
            for reason in f["reasons"]:
                flag_reasons[reason] += 1
                flag_accepted[reason] += decision == "accepted"
    blind_pred: set[tuple[Any, ...]] = set()
    blind_gold: set[tuple[Any, ...]] = set()
    chars_gold = chars_found = 0
    for k in store.blind:
        rec = store.records.get(k, {})
        if rec.get("status") != "accepted" or "blind_spans" not in rec:
            continue
        b = {(k, *s) for s in rec["blind_spans"]}
        g = {(k, *s) for s in rec["spans"]}
        blind_pred |= b
        blind_gold |= g
        covered = {i for _, s, e, _l in b for i in range(s, e)}
        for _, s, e, _l in g:
            chars_gold += e - s
            chars_found += sum(i in covered for i in range(s, e))
    return {
        "docs": len(store.order),
        "accepted": len(accepted),
        "rejected": sum(store.records.get(k, {}).get("status") == "rejected" for k in store.order),
        "final_spans": sum(len(store.records[k]["spans"]) for k in accepted),
        "planted_kept": planted_kept,
        "planted_removed": planted_removed,
        "spans_added_in_review": added,
        "flags_by_reason": dict(flag_reasons),
        "flags_accepted_by_reason": dict(flag_accepted),
        "blind_sample": {
            "docs": sum(1 for k in store.blind if "blind_spans" in store.records.get(k, {})),
            "strict_vs_final": _prf(blind_pred, blind_gold),
            "gold_chars_found_blind": chars_found,
            "gold_chars": chars_gold,
        },
        "review_minutes": round(
            sum(r.get("seconds", 0) + r.get("blind_seconds", 0) for r in store.records.values())
            / 60,
            1,
        ),
    }


def freeze(root: Path) -> dict[str, Any]:
    from privymed.evaluation.runner import _git_state

    store = ReviewStore(root)
    missing = [k for k in store.order if "status" not in store.records.get(k, {})]
    blind_missing = [k for k in store.blind if "blind_spans" not in store.records.get(k, {})]
    if missing or blind_missing:
        raise SystemExit(f"not finished: {len(missing)} unreviewed, {len(blind_missing)} blind")
    final_docs = []
    for k in store.order:
        rec = store.records[k]
        if rec["status"] != "accepted":
            continue
        doc = store.docs[k]
        planted_fmt = {(s.start, s.end, s.label.value): s.fmt for s in doc.spans}
        spans = tuple(
            Span(start=s, end=e, label=lab, source="gold",
                 fmt=planted_fmt.get((s, e, lab), "review_added"))
            for s, e, lab in rec["spans"]
        )  # fmt: skip
        meta = {**doc.metadata, "status": "reviewed"}
        final_docs.append(Document(doc_id=k, text=doc.text, spans=spans, metadata=meta))
    write_documents(root / FINAL, final_docs)
    gen_record = json.loads((root / DRAFT).with_suffix(".record.json").read_text(encoding="utf-8"))
    manifest = {
        "version": "ood_v1",
        "files": {
            "test_ood": {
                "path": FINAL.as_posix(),
                "sha256": sha256_file(root / FINAL),
                "docs": len(final_docs),
            }
        },
        "generator": {k: gen_record[k] for k in ("prompt_version", "model", "model_digest")},
        "config": gen_record["config"],
        "review": {"blind_n": BLIND_N, "blind_seed": BLIND_SEED},
        "git": _git_state(root),
    }
    (root / MANIFEST).write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    report = review_report(store)
    (root / REPORT).parent.mkdir(parents=True, exist_ok=True)
    (root / REPORT).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    return {"docs": len(final_docs), "manifest": MANIFEST.as_posix(), "report": report}


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Review and freeze test-OOD (Milestone 2b).")
    parser.add_argument("command", choices=["flags", "serve", "status", "freeze"])
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    setup_logging("INFO")
    root = find_repo_root()
    if args.command == "flags":
        print(json.dumps(compute_flags(root), indent=1))
    elif args.command == "status":
        print(json.dumps(ReviewStore(root).status(), indent=1))
    elif args.command == "freeze":
        print(json.dumps(freeze(root), indent=1))
    else:
        import uvicorn

        print(f"Review UI: http://127.0.0.1:{args.port}  (Ctrl+C to stop; progress is saved)")
        uvicorn.run(create_app(root), host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()

"""Owner review of the test-OOD drafts, then freezing (Milestone 2b).

Usage::

    uv run privymed-review flags            # candidate spans (all evaluated systems + patterns)
    uv run privymed-review serve            # local review UI on http://127.0.0.1:8765
    uv run privymed-review status           # progress (counts only)
    uv run privymed-review backup --to DIR  # copy drafts, flags and review work (do this often)
    uv run privymed-review freeze           # test_ood.jsonl + data/manifests/ood_v1.json + report

Review protocol (see ``ood.py`` for why the gold starts from planted values):

* **Blind pass first.** ``BLIND_N`` notes are labelled from scratch with no labels or flags
  shown. They are chosen by ``blind_ids``: stratified by style (round-robin over the styles in
  a seeded random order, a seeded random note within each style), seed ``BLIND_SEED``; the
  seed, method and chosen ids are written to the manifest.
* **Sources are hidden.** The UI shows each flag's span, suggested label and kind, never which
  system or pattern proposed it, so the reviewer cannot defer to a trusted system. The sources
  are saved with each decision (``flag_sources``) for the report.
* **Protocol v3 (2026-12-04): who reviews.** The full review is done by Claude (Anthropic)
  through ``scripts/ood_claude_review.py``; each record names its ``reviewer``. The owner's
  blind labels on the stratified sample are an **independent audit**: they are never shown to
  the reviewer (no blind-pass flags), and disagreements are reported, not fed into the gold.
* **Systems stay frozen.** The first saved decision records a fingerprint of every evaluated
  system (``systems_fingerprint``); ``freeze`` refuses if it has changed, and writes it to the
  manifest for the Milestone 8 run to check.
* **Full review.** Every note shows the planted spans and the flagged candidates:
  - ``add`` flags: candidate PII that overlaps no labelled span;
  - ``boundary`` flags: a candidate that extends or straddles a labelled span (accepting it
    replaces the overlapped span — review M2b-I2);
  - for blind-sample notes, the reviewer's own blind spans that the planted gold does not
    contain, so disagreements are adjudicated.
  Every flag must be accepted or dismissed (enforced by the server); decisions are keyed by
  the flag's identity (``start:end:label:kind``), not its position.
* Candidates come from **all evaluated systems** (regex, Presidio, RoBERTa, DeBERTa, the Qwen
  LLM, the hybrid) plus detector-independent patterns and re-used planted name words, so no
  system's discoveries are favoured over another's (review M2b-I1). All systems were
  pre-registered before generation; their outputs are used only as proposals and only
  counts are reported.

What the blind pass measures (review M2b-I6): agreement between a fresh pass and the final
gold of the *same* reviewer, and how many PII spans a fresh pass finds that neither the
planted values nor any flag proposed. It does not measure the final gold's own error.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import random
import re
import shutil
import threading
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from privymed.config import find_repo_root
from privymed.data_generation import pools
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
# Gold versions for the pre-registered Milestone 8 sensitivity analysis (docs/EVALUATION.md).
FINAL_PLANTED = OOD_DIR / "test_ood_planted.jsonl"  # planted values only
FINAL_PLANTED_ADDS = OOD_DIR / "test_ood_planted_adds.jsonl"  # planted + review-added spans
REVIEW_START = OOD_DIR / "review_start.json"
MANIFEST = Path("data/manifests/ood_v1.json")
REPORT = Path("reports/data/ood_v1_review.json")
BLIND_N = 20
BLIND_SEED = 4242
PROTOCOL = "v3: full review by Claude (Anthropic); owner blind labels = independent audit"
REVIEWERS = ("owner", "claude")
BLIND_METHOD = "stratified-by-style round-robin, seeded style order and within-style order (v2)"
# What "the evaluated systems" are, for the frozen-systems rule: their code and configuration,
# plus every checkpoint the pre-registration names and the ONNX export the hybrid runs on.
SYSTEM_CODE = (
    "configs/selected_models.yaml",
    "src/privymed/detectors",
    "src/privymed/hybrid",
    "src/privymed/llm",
    "src/privymed/onnx",
)
SYSTEM_EXTRA_WEIGHTS = ("models/onnx",)
SYSTEMS = ("regex", "presidio", "roberta", "deberta", "llm", "hybrid")
TITLES = {"dr", "prof", "mr", "mrs", "ms", "miss", "sister", "nurse", "patient"}
DECISIONS = ("accepted", "dismissed")

_CITIES = "|".join(sorted({c for c, _, _ in pools.PK_CITIES}, key=len, reverse=True))
_HOSP_SUFFIX = "|".join(
    sorted({re.escape(s) for s in pools.HOSPITAL_SUFFIXES}, key=len, reverse=True)
)
_MONTH = (r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|"
          r"Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)")  # fmt: skip
_NAME = r"[A-Z][A-Za-z'-]+(?:\s+[A-Z][A-Za-z'-]+)?"
_MED_CODES = re.compile(r"(?i)^(?:ICD-?\d+|COVID-?19|SpO2|HbA1c|T[12]DM|PCR|ECG|CT|MRI)$")
PATTERNS: list[tuple[EntityType, re.Pattern[str]]] = [
    (E.EMAIL, re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    (
        E.DATE,
        re.compile(
            rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH}\.?(?:,?\s+\d{{2,4}})?\b"
            rf"|\b{_MONTH}\.?[\s-]+\d{{1,2}}(?:st|nd|rd|th)?(?:[,\s-]+\d{{4}})?\b"
            rf"|\b{_MONTH}\.?\s+\d{{4}}\b"
            r"|\b\d{1,2}[/.-]\d{1,2}[/.-](?:\d{4}|\d{2})\b|\b\d{4}[/.-]\d{1,2}[/.-]\d{1,2}\b",
            re.IGNORECASE,
        ),
    ),
    (E.CNIC, re.compile(r"(?<![\w/.-])\d{5}[-/. ]?\d{7}[-/. ]?\d(?![\w/-])")),
    (
        E.PHONE,
        re.compile(
            r"(?<![\w/.-])(?:\+\d{2,3}[\s-]?\(?\d{2,4}\)?|00\d{2,3}[\s-]?\d{2,4}|\(?0\d{2,4}\)?"
            r"|\d{2,3}-\d{3})[\s./-]?\d{3,4}[\s.-]?\d{3,4}(?![\w/-])"
        ),
    ),
    (
        E.ID,
        re.compile(
            r"(?<![\w/.-])(?=[A-Za-z0-9/.#-]*\d)(?=[A-Za-z0-9/.#-]*[A-Za-z])"
            r"[A-Za-z0-9#][A-Za-z0-9/.#-]{3,}[A-Za-z0-9](?![\w/-])"
            r"|\b\d{2,3}[ .]\d{3}[ .]\d{3}\b"
        ),
    ),
    (E.STAFF, re.compile(rf"(?i:\b(?:Dr|Prof|Sister|Nurse)\b\.?)\s+{_NAME}")),
    (E.PATIENT, re.compile(rf"(?i:\b(?:Mr|Mrs|Ms|Miss)\b\.?)\s+{_NAME}")),
    (
        E.HOSPITAL,
        re.compile(
            rf"(?:\b[A-Z][A-Za-z'&-]+\s+){{1,4}}(?:{_HOSP_SUFFIX})\b"
            rf"|(?:\b[A-Z][A-Z'&-]+\s+){{1,4}}(?:{_HOSP_SUFFIX.upper()})\b"
        ),
    ),
    (
        E.ADDRESS,
        re.compile(
            rf"\b(?:House|H\.|H#|Flat|Plot|Apt\.?|Apartment|Street)\s*(?:No\.?\s*)?[\w/-]+"
            rf"[^\n]{{0,60}}?\b(?:{_CITIES})\b(?:,\s*Pakistan)?"
            rf"|\b(?:{_CITIES}),\s+[^\n]{{3,60}}?,\s+(?:Street|St\.?)\s*\d+(?:,\s*House\s*\d+)?"
            r"|\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b"
        ),
    ),
]


# ------------------------------------------------------------------ flags
def _trim(text: str, s: int, e: int) -> tuple[int, int]:
    """Strip whitespace and trailing punctuation; keep the full stop of an initial
    ("Ayesha K.") — the annotation-guide rule (review M2b-I3)."""
    while s < e and text[s].isspace():
        s += 1
    while e > s:
        c = text[e - 1]
        if (
            c.isspace()
            or c in ",;:"
            or (
                c == "."
                and not (
                    e - s >= 2
                    and text[e - 2].isupper()
                    and (e - s == 2 or not text[e - 3].isalpha())
                )
            )
        ):
            e -= 1
        else:
            break
    return s, e


def _strip_title(text: str, s: int, e: int) -> int:
    m = re.match(r"(?i)(?:dr|prof|sister|nurse|mr|mrs|ms|miss)\b\.?\s+", text[s:e])
    return s + m.end() if m else s


def flag_id(f: dict[str, Any]) -> str:
    return f"{f['start']}:{f['end']}:{f['label']}:{f['kind']}"


def candidate_flags(doc: Document, systems: dict[str, list[Span]]) -> list[dict[str, Any]]:
    """Candidates with a suggested label, a kind ("add" / "boundary") and reasons."""
    text, gold = doc.text, list(doc.spans)
    raw: list[tuple[int, int, EntityType, str]] = []
    for g in gold:
        if g.label in (E.PATIENT, E.STAFF):  # planted name words used elsewhere
            for word in re.findall(r"[^\W\d_]{2,}", text[g.start : g.end]):
                if word.casefold() not in TITLES:
                    pattern = rf"(?<!\w){re.escape(word)}(?!\w)"
                    for m in re.finditer(pattern, text, re.IGNORECASE):
                        raw.append((m.start(), m.end(), g.label, "name word"))
        raw.extend(_extensions(text, g))
    for label, pattern_re in PATTERNS:
        for m in pattern_re.finditer(text):
            s = _strip_title(text, m.start(), m.end())
            if label is E.ID and _MED_CODES.match(text[s : m.end()]):
                continue
            raw.append((s, m.end(), label, "pattern"))
    for name, spans in systems.items():
        raw.extend((sp.start, sp.end, sp.label, name) for sp in spans)

    out: list[dict[str, Any]] = []
    for s, e, label, reason in raw:
        s, e = _trim(text, s, e)
        if e <= s:
            continue
        overlapping = [g for g in gold if s < g.end and g.start < e]
        if any(g.start <= s and e <= g.end for g in overlapping):
            continue  # inside a labelled span: nothing new to decide
        kind = "boundary" if overlapping else "add"
        same = next(
            (f for f in out if f["label"] == label.value and f["kind"] == kind
             and s < f["end"] and f["start"] < e),
            None,
        )  # fmt: skip
        if same:  # merge only same-label, same-kind candidates (review M2b-I5)
            same["start"], same["end"] = min(same["start"], s), max(same["end"], e)
            same["reasons"] = sorted(set(same["reasons"]) | {reason})
        else:
            out.append({"start": s, "end": e, "label": label.value, "kind": kind,
                        "reasons": [reason]})  # fmt: skip
    out.sort(key=lambda f: (f["start"], f["end"], f["label"]))
    for f in out:
        f["id"] = flag_id(f)
    return out


def _extensions(text: str, g: Span) -> list[tuple[int, int, EntityType, str]]:
    """Gold spans that look truncated: a day before a date, a year after it, a capitalised
    or hyphenated continuation after a name (review M2b-I2)."""
    out = []
    if g.label is E.DATE:
        window = text[max(0, g.start - 12) : g.start]
        before = re.search(r"\b\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?$", window)
        if before:
            out.append((g.start - len(before.group()), g.end, E.DATE, "extension"))
        after = re.match(r",?\s+\d{4}\b", text[g.end : g.end + 7])
        if after:
            out.append((g.start, g.end + after.end(), E.DATE, "extension"))
    elif g.label in (E.PATIENT, E.STAFF):
        after = re.match(r"(?:-[A-Z][a-z]+|\s+[A-Z][a-z]{2,})", text[g.end : g.end + 30])
        if after:
            out.append((g.start, g.end + after.end(), g.label, "extension"))
    return out


def _run_systems(texts: list[str]) -> dict[str, list[list[Span]]]:
    from privymed.evaluation.runner import SYSTEMS as FACTORIES

    params: dict[str, tuple[str, dict[str, Any]]] = {
        "regex": ("regex", {}),
        "presidio": ("presidio", {}),
        "roberta": ("onnx", {"variant": "fp32"}),
        "deberta": ("transformer", {"checkpoint": "models/deberta_s42"}),
        "llm": ("llm", {}),
        "hybrid": ("hybrid", {"backend": "onnx"}),
    }
    out: dict[str, list[list[Span]]] = {}
    for name in SYSTEMS:
        factory, kwargs = params[name]
        det = FACTORIES[factory](**kwargs)
        if getattr(det, "prefers_batch", False):
            out[name] = det.detect_batch(texts)
        else:
            out[name] = [det.detect(t) for t in texts]
        log.info("flags: %s done (%d docs)", name, len(texts))
    return out


def compute_flags(root: Path) -> dict[str, int]:
    docs = read_documents(root / DRAFT)
    preds = _run_systems([d.text for d in docs])
    lines = []
    counts: Counter[str] = Counter()
    for i, doc in enumerate(docs):
        flags = candidate_flags(doc, {name: preds[name][i] for name in SYSTEMS})
        for f in flags:
            counts.update(f["reasons"])
            counts["kind:" + f["kind"]] += 1
        lines.append(json.dumps({"doc_id": doc.doc_id, "flags": flags}))
    _atomic_write(root / FLAGS, "\n".join(lines) + "\n")
    counts["docs"] = len(docs)
    counts["flags"] = sum(len(json.loads(x)["flags"]) for x in lines)
    return dict(sorted(counts.items()))


# ------------------------------------------------------------------ review state
def blind_ids(styles: dict[str, str | None], n: int = BLIND_N, seed: int = BLIND_SEED) -> list[str]:
    """The blind sample, stratified by style: one note per style in a seeded random style
    order, then a second round, and so on, until ``n`` notes. Within a style the notes are in
    a seeded random order. Every style is covered when ``n`` >= the number of styles, and no
    two styles differ by more than one note unless a style runs out."""
    rng = random.Random(seed)
    groups: dict[str, list[str]] = {}
    for doc_id in sorted(styles):
        groups.setdefault(str(styles[doc_id]), []).append(doc_id)
    order = sorted(groups)
    for key in order:
        rng.shuffle(groups[key])
    rng.shuffle(order)
    picked: list[str] = []
    target = min(n, len(styles))
    for depth in range(max((len(g) for g in groups.values()), default=0)):
        for key in order:
            if len(picked) == target:
                return sorted(picked)
            if depth < len(groups[key]):
                picked.append(groups[key][depth])
    return sorted(picked)


def blind_per_style(styles: dict[str, str | None], picked: Sequence[str]) -> dict[str | None, int]:
    counts = Counter(styles[k] for k in picked)
    return dict(sorted(counts.items(), key=lambda kv: str(kv[0])))


def _tree_hashes(root: Path, rel: str, pattern: str) -> list[str]:
    base = root / rel
    if base.is_file():
        return [f"{rel}\t{sha256_file(base)}"]
    if not base.is_dir():
        return [f"{rel}\tabsent"]
    files = sorted(f for f in base.rglob(pattern) if f.is_file() and "__pycache__" not in f.parts)
    return [f"{f.relative_to(root).as_posix()}\t{sha256_file(f)}" for f in files]


def _checkpoints(node: Any) -> list[str]:
    if isinstance(node, dict):
        own = [str(v) for k, v in node.items() if k == "checkpoint"]
        return own + [c for v in node.values() for c in _checkpoints(v)]
    if isinstance(node, list):
        return [c for v in node for c in _checkpoints(v)]
    return []


def systems_fingerprint(root: Path) -> str:
    """SHA-256 over the evaluated systems' code, configuration and named weights."""
    import yaml

    lines = [h for rel in SYSTEM_CODE for h in _tree_hashes(root, rel, "*.py")]
    weights = set(SYSTEM_EXTRA_WEIGHTS)
    selected = root / "configs/selected_models.yaml"
    if selected.is_file():
        weights |= set(_checkpoints(yaml.safe_load(selected.read_text(encoding="utf-8"))))
    lines += [h for rel in sorted(weights) for h in _tree_hashes(root, rel, "*")]
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def _sha(path: Path) -> str | None:
    return sha256_file(path) if path.is_file() else None


class ReviewStore:
    """review.jsonl: one record per reviewed note, tied to the draft and flags it was made on."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.docs = {d.doc_id: d for d in read_documents(root / DRAFT)}
        self.order = sorted(self.docs)
        self.draft_sha = _sha(root / DRAFT)
        self.flags_sha = _sha(root / FLAGS)
        self.flags: dict[str, list[dict[str, Any]]] = {}
        if (root / FLAGS).is_file():
            for line in (root / FLAGS).read_text(encoding="utf-8").splitlines():
                rec = json.loads(line)
                self.flags[rec["doc_id"]] = rec["flags"]
        self.styles: dict[str, str | None] = {
            k: (str(d.metadata["style"]) if "style" in d.metadata else None)
            for k, d in self.docs.items()
        }
        self.blind = blind_ids(self.styles)
        self.records: dict[str, dict[str, Any]] = {}
        if (root / REVIEW).is_file():
            for line in (root / REVIEW).read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rec = json.loads(line)
                    self.records[rec["doc_id"]] = rec
        self.lock = threading.Lock()

    def flags_for(self, doc_id: str) -> list[dict[str, Any]]:
        """The stored flags. Protocol v3: the owner's blind spans are an independent audit of
        the reviewed gold, so they are never shown to the reviewer as flags."""
        return [dict(f) for f in self.flags.get(doc_id, [])]

    def save(self, doc_id: str, update: dict[str, Any]) -> dict[str, Any]:
        doc = self.docs[doc_id]
        with self.lock:  # read-modify-write and the file write under one lock (review M2b-M10)
            rec = dict(self.records.get(doc_id, {"doc_id": doc_id}))
            rec["draft_sha256"] = self.draft_sha
            if "blind_spans" in update:
                # Protocol v3: the owner's audit may follow Claude's review; the blind screen
                # receives the note text only, so the reviewed labels stay unseen.
                if "blind_spans" in rec:
                    raise ValueError("blind pass already saved for this note")
                rec["blind_spans"] = _checked(doc, update["blind_spans"])
                rec["blind_seconds"] = float(update.get("seconds", 0))
            if "status" in update:
                if update["status"] not in ("accepted", "rejected"):
                    raise ValueError("status must be accepted or rejected")
                decisions = dict(update.get("flag_decisions", {}))
                if update["status"] == "accepted":
                    ids = {f["id"] for f in self._flags_with(doc_id, rec)}
                    if set(decisions) != ids or not set(decisions.values()) <= set(DECISIONS):
                        raise ValueError("every flag must be accepted or dismissed")
                reviewer = update.get("reviewer", "owner")
                if reviewer not in REVIEWERS:
                    raise ValueError("unknown reviewer")
                rec["reviewer"] = reviewer
                if reviewer == "claude":
                    rec["reviewer_model"] = str(update.get("reviewer_model", ""))[:64]
                rec["status"] = update["status"]
                rec["reason"] = str(update.get("reason", ""))[:200]
                rec["spans"] = _checked(doc, update.get("spans", []))
                rec["flag_decisions"] = decisions
                rec["flags_sha256"] = self.flags_sha
                rec["seconds"] = float(update.get("seconds", 0))
                rec["flag_sources"] = {
                    f["id"]: f["reasons"] for f in self._flags_with(doc_id, rec)
                }  # never sent to the UI; kept for the report
            rec["updated"] = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
            self._mark_review_start()
            records = {**self.records, doc_id: rec}
            body = "\n".join(json.dumps(records[k]) for k in self.order if k in records)
            _atomic_write(self.root / REVIEW, body + "\n")
            self.records = records  # memory changes only after a successful write
        return rec

    def _mark_review_start(self) -> None:
        """At the first saved decision, record what the evaluated systems are (frozen rule)."""
        path = self.root / REVIEW_START
        if path.is_file():
            return
        start = {
            "started": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
            "systems_fingerprint": systems_fingerprint(self.root),
            "draft_sha256": self.draft_sha,
        }
        _atomic_write(path, json.dumps(start, indent=2) + "\n")

    def _flags_with(self, doc_id: str, rec: dict[str, Any]) -> list[dict[str, Any]]:
        saved = self.records.get(doc_id)
        self.records[doc_id] = rec
        try:
            return self.flags_for(doc_id)
        finally:
            if saved is None:
                self.records.pop(doc_id, None)
            else:
                self.records[doc_id] = saved

    def status(self) -> dict[str, int]:
        return {
            "docs": len(self.order),
            "blind_total": len(self.blind),
            "blind_done": sum("blind_spans" in self.records.get(i, {}) for i in self.blind),
            "reviewed": sum("status" in r for r in self.records.values()),
            "rejected": sum(r.get("status") == "rejected" for r in self.records.values()),
        }


# Longest gold span in train/dev is 69 characters and none crosses a line break. A longer
# selection is a mis-selection: a triple-click selects the whole note (owner audit, 2026-12-04).
MAX_SPAN_CHARS = 100


def span_problem(text: str, start: int, end: int) -> str | None:
    """Why a reviewer span cannot be one PII value, or None. Mirrored in review_core.mjs."""
    if end - start > MAX_SPAN_CHARS:
        n = end - start
        return f"selection too long ({n} characters; one value is at most {MAX_SPAN_CHARS})"
    if "\n" in text[start:end]:
        return "selection crosses a line break; select one value at a time"
    return None


def _checked(doc: Document, spans: Sequence[Sequence[Any]]) -> list[list[Any]]:
    """Validate reviewer spans with the gold invariants (bounds, no overlap, trimmed)."""
    for s, e, _ in spans:
        problem = span_problem(doc.text, int(s), int(e))
        if problem:
            raise ValueError(problem)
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
    here = Path(__file__).parent

    no_cache = {"Cache-Control": "no-store"}  # a fixed UI must reach an already-open browser

    @app.get("/")
    def index() -> Any:
        return FileResponse(here / "review_ui.html", media_type="text/html", headers=no_cache)

    @app.get("/review_core.mjs")
    def core() -> Any:
        return FileResponse(
            here / "review_core.mjs", media_type="text/javascript", headers=no_cache
        )

    @app.get("/api/state")
    def state() -> dict[str, Any]:
        return {"order": store.order, "blind": store.blind, "status": store.status(),
                "records": {k: {x: v.get(x) for x in ("status", "blind_spans")}
                            for k, v in store.records.items()}}  # fmt: skip

    @app.get("/api/doc/{doc_id}")
    def get_doc(doc_id: str, blind: bool = False) -> dict[str, Any]:
        if doc_id not in store.docs:
            raise HTTPException(404, "unknown document")
        d = store.docs[doc_id]
        if blind:  # the audit screen: text only, no planted values, flags or reviewed labels
            if doc_id not in store.blind:
                raise HTTPException(404, "not a blind-sample note")
            own = store.records.get(doc_id, {}).get("blind_spans")
            return {"doc_id": doc_id, "text": d.text, "style": d.metadata.get("style"),
                    "planted": [], "flags": [], "blind": True,
                    "record": {"blind_spans": own} if own is not None else None}  # fmt: skip
        return {
            "doc_id": doc_id,
            "text": d.text,
            "style": d.metadata.get("style"),
            "planted": [[s.start, s.end, s.label.value] for s in d.spans],
            # The proposing source ("reasons") is withheld from the reviewer.
            "flags": [
                {k: v for k, v in f.items() if k != "reasons"} for f in store.flags_for(doc_id)
            ],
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
            reason = str(exc)
            msg = reason if ("flag" in reason or "blind" in reason) else type(exc).__name__
            raise HTTPException(422, f"not saved: {msg}") from None
        return {"ok": True, "status": store.status()}

    return app


# ------------------------------------------------------------------ report + freeze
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
    by_reason: Counter[str] = Counter()
    accepted_by_reason: Counter[str] = Counter()
    by_kind: Counter[str] = Counter()
    for k in accepted:
        rec = store.records[k]
        final = {tuple(s) for s in rec["spans"]}
        planted = {(s.start, s.end, s.label.value) for s in store.docs[k].spans}
        planted_kept += len(final & planted)
        planted_removed += len(planted - final)
        added += len(final - planted)
        for f in store.flags_for(k):
            decision = rec["flag_decisions"].get(f["id"])
            by_kind[f"{f['kind']}:{decision}"] += 1
            for reason in f["reasons"]:
                by_reason[reason] += 1
                accepted_by_reason[reason] += decision == "accepted"
    blind_pred: set[tuple[Any, ...]] = set()
    blind_gold: set[tuple[Any, ...]] = set()
    chars_gold = chars_found = fresh_only = fresh_only_kept = disputed = 0
    for k in store.blind:
        rec = store.records.get(k, {})
        if rec.get("status") != "accepted" or "blind_spans" not in rec:
            continue
        stored = store.flags.get(k, [])
        planted_spans = list(store.docs[k].spans)
        final_spans = rec["spans"]
        for s, e, _lab in rec["blind_spans"]:
            proposed = any(s < p.end and p.start < e for p in planted_spans) or any(
                s < f["end"] and f["start"] < e for f in stored
            )
            in_final = any(s < fe and fs < e for fs, fe, _ in final_spans)
            if not proposed:
                fresh_only += 1
                fresh_only_kept += in_final
            if not in_final:
                disputed += 1
        blind_pred |= {(k, *s) for s in rec["blind_spans"]}
        blind_gold |= {(k, *s) for s in final_spans}
        covered = {i for s, e, _ in rec["blind_spans"] for i in range(s, e)}
        for s, e, _ in final_spans:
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
        "flags_by_reason": dict(sorted(by_reason.items())),
        "flags_accepted_by_reason": dict(sorted(accepted_by_reason.items())),
        "flag_decisions_by_kind": dict(sorted(by_kind.items())),
        "reviewers": dict(
            sorted(Counter(store.records[k].get("reviewer", "owner") for k in accepted).items())
        ),
        "blind_pass": {
            "note": (
                "owner audit: the owner's blind labels vs. the final gold reviewed by Claude; "
                "independent (blind labels were never shown to the reviewer)"
            ),
            "docs": sum(1 for k in store.blind if "blind_spans" in store.records.get(k, {})),
            "strict_vs_final": _prf(blind_pred, blind_gold),
            "final_gold_chars_found_blind": chars_found,
            "final_gold_chars": chars_gold,
            "blind_spans_not_proposed_by_planted_or_flags": fresh_only,
            "of_which_kept_in_final": fresh_only_kept,
            "blind_spans_with_no_overlap_in_final": disputed,
        },
        "review_minutes": round(
            sum(r.get("seconds", 0) + r.get("blind_seconds", 0) for r in store.records.values())
            / 60,
            1,
        ),
    }


def freeze(root: Path, force: bool = False, allow_dirty: bool = False) -> dict[str, Any]:
    from privymed.evaluation.runner import _git_state

    store = ReviewStore(root)
    stale = [k for k, r in store.records.items() if r.get("draft_sha256") != store.draft_sha]
    if stale:
        raise SystemExit(f"{len(stale)} review records were made on a different draft")
    missing = [k for k in store.order if "status" not in store.records.get(k, {})]
    blind_missing = [k for k in store.blind if "blind_spans" not in store.records.get(k, {})]
    if missing or blind_missing:
        raise SystemExit(f"not finished: {len(missing)} unreviewed, {len(blind_missing)} blind")
    for k in store.order:  # re-check every accepted note under the current flags
        rec = store.records[k]
        if rec["status"] == "accepted":
            ids = {f["id"] for f in store.flags_for(k)}
            if set(rec["flag_decisions"]) != ids:
                raise SystemExit(f"{k}: flag decisions do not match the current flags")
    git = _git_state(root)
    if git.get("dirty") and not allow_dirty:
        raise SystemExit("working tree has uncommitted changes (use --allow-dirty to override)")
    if (root / MANIFEST).is_file() and not force:
        raise SystemExit(f"{MANIFEST} exists: test-OOD is already frozen (use --force)")
    start = json.loads((root / REVIEW_START).read_text(encoding="utf-8"))
    fingerprint = systems_fingerprint(root)
    if start["systems_fingerprint"] != fingerprint:
        raise SystemExit("the evaluated systems changed after the review started (frozen rule)")

    final_docs: list[Document] = []
    planted_docs: list[Document] = []
    adds_docs: list[Document] = []
    for k in store.order:
        rec = store.records[k]
        if rec["status"] != "accepted":
            continue
        doc = store.docs[k]
        planted_fmt = {(s.start, s.end, s.label.value): s.fmt for s in doc.spans}
        spans = tuple(
            Span(start=s, end=e, label=EntityType(lab), source="gold",
                 fmt=planted_fmt.get((s, e, lab), "review_added"))
            for s, e, lab in rec["spans"]
        )  # fmt: skip
        meta = {**doc.metadata, "status": "reviewed"}
        final_docs.append(Document(doc_id=k, text=doc.text, spans=spans, metadata=meta))
        # Sensitivity versions over the same notes: the planted values unchanged, and the
        # planted values plus review-added spans that overlap no planted span.
        planted = tuple(
            Span(start=sp.start, end=sp.end, label=sp.label, source="gold", fmt=sp.fmt)
            for sp in doc.spans
        )
        added = tuple(
            sp for sp in spans if not any(sp.start < g.end and g.start < sp.end for g in planted)
        )
        planted_docs.append(
            Document(doc_id=k, text=doc.text, spans=planted,
                     metadata={**doc.metadata, "status": "planted_only"})
        )  # fmt: skip
        adds_docs.append(
            Document(doc_id=k, text=doc.text, spans=planted + added,
                     metadata={**doc.metadata, "status": "planted_plus_adds"})
        )  # fmt: skip
    write_documents(root / FINAL, final_docs)
    write_documents(root / FINAL_PLANTED, planted_docs)
    write_documents(root / FINAL_PLANTED_ADDS, adds_docs)
    gen = json.loads((root / DRAFT).with_suffix(".record.json").read_text(encoding="utf-8"))
    manifest = {
        "version": "ood_v1",
        "files": {
            "test_ood": {
                "path": FINAL.as_posix(),
                "sha256": sha256_file(root / FINAL),
                "docs": len(final_docs),
            },
            "test_ood_planted": {
                "path": FINAL_PLANTED.as_posix(),
                "sha256": sha256_file(root / FINAL_PLANTED),
                "docs": len(planted_docs),
            },
            "test_ood_planted_adds": {
                "path": FINAL_PLANTED_ADDS.as_posix(),
                "sha256": sha256_file(root / FINAL_PLANTED_ADDS),
                "docs": len(adds_docs),
            },
            "ood_draft": {"path": DRAFT.as_posix(), "sha256": store.draft_sha},
        },
        "systems_fingerprint": fingerprint,
        "review_started": start["started"],
        "review_sha256": _sha(root / REVIEW),
        "flags_sha256": store.flags_sha,
        "generator": {k: gen.get(k) for k in ("prompt_version", "model", "model_digest", "git")},
        "config": gen.get("config"),
        "review": {
            "protocol": PROTOCOL,
            "reviewer": "Claude (Anthropic) under the documented protocol",
            "audit": "owner's blind labels on the stratified blind sample",
            "blind_n": BLIND_N,
            "blind_seed": BLIND_SEED,
            "blind_method": BLIND_METHOD,
            "blind_ids": store.blind,
            "blind_per_style": blind_per_style(store.styles, store.blind),
        },
        "git": git,
    }
    _atomic_write(root / MANIFEST, json.dumps(manifest, indent=2) + "\n")
    report = review_report(store)
    _atomic_write(root / REPORT, json.dumps(report, indent=2) + "\n")
    return {"docs": len(final_docs), "manifest": MANIFEST.as_posix(), "report": report}


def backup(root: Path, target: Path) -> Path:
    """Copy drafts, flags, review work and records to ``target`` (outside the repo):
    the review is human work that cannot be regenerated (review M2b-I8)."""
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = target / f"privymed_ood_v1_backup_{stamp}"
    dest.mkdir(parents=True)
    for path in sorted((root / OOD_DIR).glob("*")):
        if path.is_file() and not path.name.endswith(".tmp"):
            shutil.copy2(path, dest / path.name)
    digest = hashlib.sha256()
    for path in sorted(dest.glob("*")):
        digest.update(path.read_bytes())
    (dest / "BACKUP_SHA256.txt").write_text(digest.hexdigest() + "\n", encoding="utf-8")
    return dest


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Review and freeze test-OOD (Milestone 2b).")
    parser.add_argument("command", choices=["flags", "serve", "status", "freeze", "backup"])
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--to", type=Path, help="backup: target directory outside the repo")
    parser.add_argument("--force", action="store_true", help="freeze: overwrite the manifest")
    parser.add_argument("--allow-dirty", action="store_true")
    args = parser.parse_args(argv)
    setup_logging("INFO")
    root = find_repo_root()
    if args.command == "flags":
        print(json.dumps(compute_flags(root), indent=1))
    elif args.command == "status":
        print(json.dumps(ReviewStore(root).status(), indent=1))
    elif args.command == "freeze":
        print(json.dumps(freeze(root, args.force, args.allow_dirty), indent=1))
    elif args.command == "backup":
        if args.to is None:
            raise SystemExit("--to DIR is required")
        print(f"backup written to {backup(root, args.to)}")
    else:
        import uvicorn

        print(f"Review UI: http://127.0.0.1:{args.port}  (Ctrl+C to stop; progress is saved)")
        uvicorn.run(create_app(root), host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()

"""Test-OOD review by Claude (protocol v3, docs/OOD.md).

Usage:
    uv run python scripts/ood_claude_review.py show START COUNT   # notes to review
    uv run python scripts/ood_claude_review.py apply DECISIONS.json
    uv run python scripts/ood_claude_review.py status

``show`` prints each note with its planted spans and its flags, exactly what the review UI
shows: no flag sources and none of the owner's blind (audit) labels. ``apply`` saves decisions
through ``ReviewStore`` with the same validation as the UI, recording ``reviewer: claude``.

Decisions file: a JSON list, one object per note::

    {"doc": "ood_v1_0003",
     "flags": {"0": "A", "1": "X", "2": "PHONE"},   # every flag: A accept, X dismiss, or a label
     "remove": [4],                                 # planted span indices to drop
     "relabel": {"2": "STAFF"},                     # planted span index -> label
     "add": [["Mrs. Khan's", 1, "PATIENT", "Khan"]],# [context, occurrence, label, span text]
     "reject": null}                                # or a reason: the note is unusable

Order: removals and relabels on the planted spans, then accepted flags (each replaces the
spans it overlaps, as in the UI), then additions. Overlapping results are refused.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from privymed.config import find_repo_root
from privymed.data_generation.ood_review import ReviewStore
from privymed.schema import EntityType

MODEL = "claude-opus-5-5"
LABELS = {t.value for t in EntityType}


def _mark(text: str, spans: list[tuple[int, int, str]]) -> str:
    out, pos = [], 0
    for s, e, lab in sorted(spans):
        out.append(text[pos:s])
        out.append(f"[{lab}: {text[s:e]}]")
        pos = e
    out.append(text[pos:])
    return "".join(out)


def show(store: ReviewStore, start: int, count: int) -> None:
    for doc_id in store.order[start : start + count]:
        doc = store.docs[doc_id]
        planted = [(s.start, s.end, s.label.value) for s in doc.spans]
        flags = store.flags_for(doc_id)
        done = store.records.get(doc_id, {}).get("status")
        print(f"=== {doc_id} | style {doc.metadata.get('style')} | {len(planted)} planted | "
              f"{len(flags)} flags{' | ALREADY REVIEWED' if done else ''}")  # fmt: skip
        print(_mark(doc.text, planted))
        print("planted:")
        for i, (s, e, lab) in enumerate(planted):
            print(f"  p{i} {lab:8} {doc.text[s:e]!r}")
        print("flags (source not shown):")
        for i, f in enumerate(flags):
            ctx = doc.text[max(0, f["start"] - 25) : f["end"] + 25].replace("\n", " ")
            print(f"  f{i} {f['kind']:8} {f['label']:8} {doc.text[f['start'] : f['end']]!r}"
                  f"  ...{ctx}...")  # fmt: skip
        print()


def _locate(text: str, context: str, occurrence: int, surface: str) -> tuple[int, int]:
    at = -1
    for _ in range(occurrence):
        at = text.find(context, at + 1)
        if at < 0:
            raise ValueError(f"context {context!r} occurrence {occurrence} not found")
    inner = context.find(surface)
    if inner < 0:
        raise ValueError(f"span text {surface!r} not inside context {context!r}")
    return at + inner, at + inner + len(surface)


def _overlaps(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return bool(a["start"] < b["end"] and b["start"] < a["end"])


def decide(store: ReviewStore, d: dict[str, Any]) -> dict[str, Any]:
    doc_id = d["doc"]
    doc = store.docs[doc_id]
    if d.get("reject"):
        return {"status": "rejected", "reason": str(d["reject"]), "reviewer": "claude",
                "reviewer_model": MODEL}  # fmt: skip
    planted = [{"start": s.start, "end": s.end, "label": s.label.value} for s in doc.spans]
    removed = {int(i) for i in d.get("remove", [])}
    for i, lab in d.get("relabel", {}).items():
        if lab not in LABELS:
            raise ValueError(f"{doc_id}: unknown label {lab}")
        planted[int(i)]["label"] = lab
    spans = [sp for i, sp in enumerate(planted) if i not in removed]
    flags = store.flags_for(doc_id)
    given = {int(k): v for k, v in d.get("flags", {}).items()}
    if set(given) != set(range(len(flags))):
        raise ValueError(f"{doc_id}: decide every flag (have {sorted(given)}, need {len(flags)})")
    decisions = {}
    for i, f in enumerate(flags):
        verdict = given[i]
        if verdict == "X":
            decisions[f["id"]] = "dismissed"
            continue
        label = f["label"] if verdict == "A" else verdict
        if label not in LABELS:
            raise ValueError(f"{doc_id}: unknown decision {verdict} for f{i}")
        span = {"start": f["start"], "end": f["end"], "label": label}
        spans = [sp for sp in spans if not _overlaps(sp, span)] + [span]
        decisions[f["id"]] = "accepted"
    for context, occurrence, label, surface in d.get("add", []):
        s, e = _locate(doc.text, context, int(occurrence), surface)
        span = {"start": s, "end": e, "label": label}
        if any(_overlaps(sp, span) for sp in spans):
            raise ValueError(f"{doc_id}: added {surface!r} overlaps an existing span")
        spans.append(span)
    payload = [
        [sp["start"], sp["end"], sp["label"]] for sp in sorted(spans, key=lambda x: x["start"])
    ]
    return {"status": "accepted", "spans": payload, "flag_decisions": decisions,
            "reviewer": "claude", "reviewer_model": MODEL}  # fmt: skip


def main() -> None:
    store = ReviewStore(find_repo_root())
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "show":
        show(store, int(sys.argv[2]), int(sys.argv[3]))
    elif cmd == "apply":
        items = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
        updates = [(d["doc"], decide(store, d)) for d in items]  # validate all before saving
        for doc_id, update in updates:
            store.save(doc_id, update)
        print(f"saved {len(updates)}; status {store.status()}")
    else:
        recs = store.records.values()
        print({**store.status(), "by_claude": sum(r.get("reviewer") == "claude" for r in recs)})


if __name__ == "__main__":
    main()

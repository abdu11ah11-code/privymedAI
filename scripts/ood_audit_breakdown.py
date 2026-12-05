"""Break down the owner's audit disagreements with the reviewed test-OOD gold (docs/OOD.md).

Usage: uv run python scripts/ood_audit_breakdown.py
Writes reports/data/ood_v1_audit_breakdown.json. Counts only; no note text or span strings.

Each gold span in the 20 audit notes is classed against the owner's blind spans as:
exact, boundary (overlap, same label), label (same extent, other label),
boundary+label (overlap, other extent and label) or missed (no overlap). Missed spans are
split into repeats (the same text is marked elsewhere in the note by the owner) and others.
Blind spans with no overlap in the gold are counted as extra.
"""

from __future__ import annotations

import json
from collections import Counter
from typing import Any

from privymed.config import find_repo_root
from privymed.data_generation.ood_review import ReviewStore

OUT = "reports/data/ood_v1_audit_breakdown.json"


def _overlaps(a: list[Any], b: list[Any]) -> bool:
    return bool(a[0] < b[1] and b[0] < a[1])


def classify(text: str, gold: list[list[Any]], blind: list[list[Any]]) -> Counter[str]:
    out: Counter[str] = Counter()
    blind_texts = {text[s:e] for s, e, _ in blind}
    for g in gold:
        hits = [b for b in blind if _overlaps(g, b)]
        if not hits:
            kind = "missed_repeat" if text[g[0] : g[1]] in blind_texts else "missed_other"
        elif any(b[:2] == g[:2] and b[2] == g[2] for b in hits):
            kind = "exact"
        elif any(b[:2] == g[:2] for b in hits):
            kind = "label"
        elif any(b[2] == g[2] for b in hits):
            kind = "boundary"
        else:
            kind = "boundary+label"
        out[kind] += 1
        out[f"{kind}:{g[2]}"] += 1
    out["extra"] = sum(not any(_overlaps(b, g) for g in gold) for b in blind)
    return out


def main() -> None:
    root = find_repo_root()
    store = ReviewStore(root)
    total: Counter[str] = Counter()
    for k in store.blind:
        rec = store.records[k]
        total += classify(store.docs[k].text, rec["spans"], rec["blind_spans"])
    kinds = ["exact", "boundary", "label", "boundary+label", "missed_repeat", "missed_other"]
    gold_n = sum(total[k] for k in kinds)
    report = {
        "docs": len(store.blind),
        "gold_spans": gold_n,
        "by_kind": {k: total[k] for k in kinds},
        "extra_blind_spans": total["extra"],
        "by_kind_and_label": {k: v for k, v in sorted(total.items()) if ":" in k},
    }
    (root / OUT).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()

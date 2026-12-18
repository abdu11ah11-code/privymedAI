"""Error taxonomy and cross-system complementarity on dev (Milestone 6).

Usage::

    uv run privymed-errors          # dev only; reads reports/eval/preds/ and reports/eval/raw/

Every gold span gets exactly one category per system:

    correct        exact boundaries and label
    boundary       overlapping prediction with the right label, wrong boundaries
    type           exact boundaries, wrong label
    boundary+type  overlapping prediction, wrong boundaries and wrong label
    missed         no prediction overlaps it (its characters leak)

and every prediction that overlaps no gold span is ``spurious`` (over-redaction).
Breakdowns: per entity type, gold format tag, document family and noise profile.
Complementarity: which gold spans each system gets right that others do not, spans no
system finds, and the "oracle" upper bounds of combining systems.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from itertools import combinations
from pathlib import Path

from privymed.config import find_repo_root
from privymed.evaluation.predictions import PREDS_DIR, llm_predictions_from_raw, read_predictions
from privymed.io import read_documents
from privymed.schema import Document, Span

CATEGORIES = ("correct", "boundary", "type", "boundary+type", "missed")

# System label -> predictions file stem (dev). The LLM is rebuilt from its raw outputs.
DEFAULT_SYSTEMS: dict[str, str] = {
    "regex": "regex_v1_dev",
    "presidio": "presidio_v1_dev",
    "roberta": "transformer_v1_dev",  # registry default (configs/selected_models.yaml)
    "deberta": "transformer_v1_dev_deberta_s42",
    "qwen": "raw:llm_v1_dev",
}


def classify(gold: Span, preds: Sequence[Span]) -> str:
    """Category of one gold span given one system's predictions for the document."""
    over = [p for p in preds if p.overlaps(gold)]
    if not over:
        return "missed"
    if any(p.key == gold.key for p in over):
        return "correct"
    if any(p.range == gold.range for p in over):
        return "type"
    if any(p.label is gold.label for p in over):
        return "boundary"
    return "boundary+type"


def _family(doc: Document) -> str:
    fam = str(doc.metadata.get("family", "?"))
    return "bundle" if "+" in fam else fam


def analyse(
    docs: Sequence[Document], systems: Mapping[str, Mapping[str, Sequence[Span]]]
) -> dict[str, object]:
    """Error categories per system, with breakdowns, plus cross-system complementarity.

    ``systems`` maps a system name to its predictions keyed by ``doc_id``.
    """
    per_system: dict[str, object] = {}
    # gold key -> {system: category}; gold keys are (doc_id, start, end, label)
    status: dict[tuple[str, int, int, str], dict[str, str]] = defaultdict(dict)
    for name, preds in systems.items():
        by_cat: Counter[str] = Counter()
        by_type: dict[str, Counter[str]] = defaultdict(Counter)
        by_fmt: dict[str, Counter[str]] = defaultdict(Counter)
        by_family: dict[str, Counter[str]] = defaultdict(Counter)
        by_noise: dict[str, Counter[str]] = defaultdict(Counter)
        spurious: Counter[str] = Counter()
        for doc in docs:
            doc_preds = preds.get(doc.doc_id, [])
            for g in doc.spans:
                cat = classify(g, doc_preds)
                status[(doc.doc_id, g.start, g.end, g.label.value)][name] = cat
                by_cat[cat] += 1
                by_type[g.label.value][cat] += 1
                by_fmt[f"{g.label.value}:{(g.fmt or 'none').split('+')[0]}"][cat] += 1
                by_family[_family(doc)][cat] += 1
                by_noise[str(doc.metadata.get("noise", "?"))][cat] += 1
            for p in doc_preds:
                if not any(p.overlaps(g) for g in doc.spans):
                    spurious[p.label.value] += 1
        per_system[name] = {
            "categories": dict(by_cat),
            "by_type": {k: dict(v) for k, v in sorted(by_type.items())},
            "worst_formats": _worst(by_fmt),
            "by_family": {k: dict(v) for k, v in sorted(by_family.items())},
            "by_noise": {k: dict(v) for k, v in sorted(by_noise.items())},
            "spurious_by_type": dict(spurious.most_common()),
        }

    names = list(systems)
    total = len(status)
    found_by = {n: {k for k, s in status.items() if s.get(n) != "missed"} for n in names}
    correct_by = {n: {k for k, s in status.items() if s.get(n) == "correct"} for n in names}
    missed_by_all = [k for k, s in status.items() if all(v == "missed" for v in s.values())]
    complement: dict[str, object] = {
        "gold_spans": total,
        "missed_by_all": len(missed_by_all),
        "missed_by_all_by_type": dict(Counter(k[3] for k in missed_by_all).most_common()),
        "oracle_union_found": {  # any system in the set overlaps the gold span (leak bound)
            "+".join(c): len(set().union(*(found_by[n] for n in c)))
            for r in (1, 2, len(names))
            for c in combinations(names, r)
        },
        "oracle_union_correct": {
            "+".join(c): len(set().union(*(correct_by[n] for n in c)))
            for r in (1, 2, len(names))
            for c in combinations(names, r)
        },
        "only_this_system_correct": {
            n: len(correct_by[n] - set().union(*(correct_by[m] for m in names if m != n)))
            for n in names
        },
    }
    return {"split": "dev", "systems": per_system, "complementarity": complement}


def _worst(
    by_key: Mapping[str, Counter[str]], n: int = 12, min_support: int = 20
) -> list[dict[str, object]]:
    """Formats with the lowest strict accuracy (at least ``min_support`` gold spans)."""
    rows = []
    for key, c in by_key.items():
        total = sum(c.values())
        if total >= min_support:
            rows.append({"format": key, "n": total, "correct_share": round(c["correct"] / total, 3),
                         "errors": {k: v for k, v in c.items() if k != "correct"}})  # fmt: skip
    return sorted(rows, key=lambda r: (r["correct_share"], -int(str(r["n"]))))[:n]


def load_systems(
    root: Path, docs: Sequence[Document], spec: Mapping[str, str]
) -> dict[str, dict[str, list[Span]]]:
    """Load saved predictions per system; a ``raw:`` stem rebuilds LLM spans from raw output."""
    out: dict[str, dict[str, list[Span]]] = {}
    for name, stem in spec.items():
        if stem.startswith("raw:"):
            out[name] = llm_predictions_from_raw(
                root / "reports/eval/raw" / f"{stem[4:]}.jsonl", docs
            )
        else:
            out[name] = read_predictions(root / PREDS_DIR / f"{stem}.jsonl")
    return out


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Error taxonomy and complementarity on dev.")
    parser.add_argument("--out", type=Path, default=Path("reports/analysis/dev_errors.json"))
    args = parser.parse_args(argv)
    root = find_repo_root()
    docs = read_documents(root / "data/synthetic/v1/dev.jsonl")  # dev only (CLAUDE.md rule 3)
    result = analyse(docs, load_systems(root, docs, DEFAULT_SYSTEMS))
    out = root / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    systems = result["systems"]
    assert isinstance(systems, dict)
    print(f"{'system':<9}" + "".join(f"{c:>14}" for c in CATEGORIES) + f"{'spurious':>10}")
    for name, s in systems.items():
        cats = s["categories"]
        print(
            f"{name:<9}"
            + "".join(f"{cats.get(c, 0):>14}" for c in CATEGORIES)
            + f"{sum(s['spurious_by_type'].values()):>10}"
        )
    print(json.dumps(result["complementarity"], indent=2))
    print(f"report: {out.relative_to(root).as_posix()}")


if __name__ == "__main__":
    main()

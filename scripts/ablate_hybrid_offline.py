"""Hybrid ablations recomputed offline from saved RoBERTa dev predictions (no GPU).

Usage: uv run python scripts/ablate_hybrid_offline.py

Reads reports/eval/preds/transformer_v1_dev_roberta_s7.jsonl (written by privymed-eval),
runs the regex detector, and scores every hybrid variant on dev, including the superseded
rule versions (A v1: drop every <2-letter name; B v1: snap to any overlapping regex span),
so those historical figures come from a committed script (CLAUDE.md rule 1).
Writes reports/analysis/hybrid_ablation_dev.json. Dev only.
"""

from __future__ import annotations

import json
from collections.abc import Sequence

from privymed.config import find_repo_root
from privymed.detectors.regex import RegexDetector
from privymed.evaluation.metrics import evaluate
from privymed.evaluation.predictions import read_predictions
from privymed.hybrid.fusion import NAMES, STRUCTURED, fuse
from privymed.io import read_documents
from privymed.schema import Span


def rule_a_v1(text: str, model: Sequence[Span]) -> list[Span]:
    """Superseded rule A: drop every name span with fewer than 2 letters."""
    return [
        m
        for m in model
        if not (m.label in NAMES and sum(c.isalpha() for c in text[m.start : m.end]) < 2)
    ]


def rule_b_v1(model: Sequence[Span], regex: Sequence[Span]) -> list[Span]:
    """Superseded rule B: snap to the first overlapping same-type regex span."""
    out = []
    for m in model:
        hit = next((r for r in regex if r.label is m.label and r.overlaps(m)), None)
        out.append(hit if (m.label in STRUCTURED and hit is not None) else m)
    return out


def main() -> None:
    root = find_repo_root()
    docs = read_documents(root / "data/synthetic/v1/dev.jsonl")
    model = read_predictions(root / "reports/eval/preds/transformer_v1_dev_roberta_s7.jsonl")
    rx = RegexDetector()
    regex = {d.doc_id: rx.detect(d.text) for d in docs}
    variants = {
        "roberta_only": dict(name_filter=False, regex_snap=False, regex_add=False),
        "full": {},
        "minus_A": dict(name_filter=False),
        "minus_B": dict(regex_snap=False),
        "minus_C": dict(regex_add=False),
    }
    rows: dict[str, dict[str, float | int]] = {}
    for name, flags in variants.items():
        preds = {d.doc_id: fuse(d.text, model[d.doc_id], regex[d.doc_id], **flags) for d in docs}  # type: ignore[arg-type]
        rows[name] = _score(docs, preds)
    # Superseded versions, for the record.
    a_v1 = {
        d.doc_id: fuse(
            d.text, rule_a_v1(d.text, model[d.doc_id]), regex[d.doc_id], name_filter=False
        )
        for d in docs
    }
    rows["superseded_A_v1_with_B_C"] = _score(docs, a_v1)
    b_v1 = {
        d.doc_id: fuse(
            d.text, rule_b_v1(model[d.doc_id], regex[d.doc_id]), regex[d.doc_id], regex_snap=False
        )
        for d in docs
    }
    rows["superseded_B_v1_with_A_C"] = _score(docs, b_v1)
    out = root / "reports/analysis/hybrid_ablation_dev.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8", newline="\n")
    for name, r in rows.items():
        scores = f"F1 {r['f1']:.4f}  P {r['precision']:.4f}  R {r['recall']:.4f}"
        print(f"{name:<26} strict {scores}  leaked {r['leaked_chars']}")
    print(f"report: {out.relative_to(root).as_posix()}")


def _score(docs: Sequence[object], preds: dict[str, list[Span]]) -> dict[str, float | int]:
    res = evaluate(docs, preds)  # type: ignore[arg-type]
    m = res.micro("strict")
    return {"f1": round(m.f1, 4), "precision": round(m.precision, 4), "recall": round(m.recall, 4),
            "tp": m.tp, "fp": m.fp, "fn": m.fn, "leaked_chars": res.leaked_chars}  # fmt: skip


if __name__ == "__main__":
    main()

"""Milestone 8 final-evaluation helpers (no test data is read here)."""

from __future__ import annotations

from privymed.evaluation.final import _ranks, sensitivity
from privymed.evaluation.metrics import evaluate
from privymed.schema import Document, EntityType, Span


def _doc(i: int) -> Document:
    text = "Patient Ali Khan seen on 01/02/2024."
    spans = [
        Span(start=8, end=16, label=EntityType.PATIENT),
        Span(start=25, end=35, label=EntityType.DATE),
    ]
    return Document(doc_id=f"d{i}", text=text, spans=spans)


def test_ties_share_a_rank() -> None:
    assert _ranks({"a": 0.9, "b": 0.9, "c": 0.5}, True) == {"a": 1, "b": 1, "c": 3}
    assert _ranks({"a": 3.0, "b": 0.0, "c": 3.0}, False) == {"a": 2, "b": 1, "c": 2}


def test_sensitivity_reports_a_flipped_pair_with_a_paired_ci() -> None:
    docs = [_doc(i) for i in range(10)]
    planted = [d.with_spans(d.spans[:1]) for d in docs]  # the "date" was added in review
    both = {d.doc_id: list(d.spans) for d in docs}
    names_only = {d.doc_id: list(d.spans[:1]) for d in docs}
    names_and_noise = {
        d.doc_id: [*d.spans[:1], Span(start=0, end=7, label=EntityType.STAFF)] for d in docs
    }
    golds = {"test_ood_planted": planted, "test_ood_planted_adds": docs, "test_ood": docs}
    preds = {"both": both, "names": names_only, "noisy": names_and_noise}
    res = {g: {s: evaluate(gd, p) for s, p in preds.items()} for g, gd in golds.items()}
    out = sensitivity(res)
    assert out["test_ood"]["rank_strict_f1"]["both"] == 1
    assert out["test_ood"]["kendall_tau_strict_f1"] == 1.0
    flipped = out["test_ood_planted"]["pairs_ordered_differently"]
    pair = next(p for p in flipped if {p["a"], p["b"]} == {"both", "names"})
    assert pair["f1_diff"] != 0
    lo, hi = pair["paired_ci95"]
    assert lo <= pair["f1_diff"] <= hi

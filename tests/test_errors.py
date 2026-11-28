"""Error taxonomy and complementarity on hand-built cases."""

from __future__ import annotations

from pathlib import Path

import pytest

from privymed.evaluation.errors import analyse, classify
from privymed.evaluation.predictions import read_predictions, run_name, write_predictions
from privymed.schema import Document, EntityType, Span

P, ST, D = EntityType.PATIENT, EntityType.STAFF, EntityType.DATE
GOLD = Span(start=10, end=20, label=P)


def s(a: int, b: int, label: EntityType) -> Span:
    return Span(start=a, end=b, label=label, source="sys")


@pytest.mark.parametrize(
    ("preds", "expected"),
    [
        ([s(10, 20, P)], "correct"),
        ([s(10, 15, P)], "boundary"),
        ([s(10, 20, ST)], "type"),
        ([s(12, 25, ST)], "boundary+type"),
        ([s(30, 40, P)], "missed"),
        ([], "missed"),
        ([s(10, 15, ST), s(10, 20, P)], "correct"),  # any exact match wins
    ],
)
def test_classify(preds: list[Span], expected: str) -> None:
    assert classify(GOLD, preds) == expected


def test_analyse_counts_spurious_and_complementarity() -> None:
    doc = Document(
        doc_id="d",
        text="x" * 50,
        spans=(Span(start=0, end=5, label=P), Span(start=10, end=15, label=D)),
        metadata={"family": "a+b", "noise": "clean"},
    )
    systems = {
        "a": {"d": [s(0, 5, P), s(30, 35, D)]},  # first right, second missed, one spurious
        "b": {"d": [s(10, 15, D)]},  # second right, first missed
    }
    result = analyse([doc], systems)
    sys_a = result["systems"]["a"]  # type: ignore[index]
    assert sys_a["categories"] == {"correct": 1, "missed": 1}
    assert sys_a["spurious_by_type"] == {"DATE": 1}
    assert sys_a["by_family"] == {"bundle": {"correct": 1, "missed": 1}}
    comp = result["complementarity"]
    assert comp["missed_by_all"] == 0  # type: ignore[index]
    assert comp["oracle_union_correct"]["a+b"] == 2  # type: ignore[index]
    assert comp["only_this_system_correct"] == {"a": 1, "b": 1}  # type: ignore[index]


def test_predictions_round_trip(tmp_path: Path) -> None:
    preds = {"d1": [s(0, 3, P)], "d2": []}
    path = tmp_path / "p.jsonl"
    write_predictions(path, preds)
    back = read_predictions(path)
    assert {k: [x.key for x in v] for k, v in back.items()} == {"d1": [(0, 3, P)], "d2": []}


def test_run_name_matches_report_naming() -> None:
    assert run_name("regex", "v1", "dev", {}) == "regex_v1_dev"
    assert (
        run_name("transformer", "v1", "dev", {"checkpoint": "models/roberta_s7"})
        == "transformer_v1_dev_roberta_s7"
    )
    assert (
        run_name("presidio", "v1", "dev", {"score_threshold": 0.5})
        == "presidio_v1_dev_score_threshold0.5"
    )


def test_llm_predictions_from_raw_fixture(tmp_path: Path) -> None:
    import json

    from privymed.evaluation.predictions import llm_predictions_from_raw

    doc = Document(doc_id="d1", text="Patient Ayesha Khan seen by Dr. Imran.")
    raw = tmp_path / "raw.jsonl"
    rows = [
        {"doc_id": "d1", "response": json.dumps({"entities": [
            {"text": "Ayesha Khan", "type": "PATIENT"}, {"text": "Dr. Imran", "type": "STAFF"}]}),
         "done_reason": "stop"},
    ]  # fmt: skip
    raw.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    preds = llm_predictions_from_raw(raw, [doc])
    assert [(doc.text[x.start : x.end], x.label) for x in preds["d1"]] == [
        ("Ayesha Khan", EntityType.PATIENT),
        ("Imran", EntityType.STAFF),  # title stripped exactly as in the detector
    ]

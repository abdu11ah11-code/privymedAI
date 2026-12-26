"""Small helpers of privymed-batch: chunking, file fingerprints, options and cell values.

No detector runs here; the values are hand-written and synthetic."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from privymed import batch
from privymed.schema import OFF_BY_DEFAULT, EntityType


def test_chunks_keeps_order_and_yields_the_rest() -> None:
    assert list(batch.chunks(iter(range(7)), 3)) == [[0, 1, 2], [3, 4, 5], [6]]
    assert list(batch.chunks(iter(range(4)), 2)) == [[0, 1], [2, 3]]
    assert list(batch.chunks(iter([]), 5)) == []


def test_fingerprint_changes_with_the_file(tmp_path: Path) -> None:
    path = tmp_path / "in.jsonl"
    path.write_bytes(b"{}\n")
    first = batch.fingerprint(path)
    assert first["bytes"] == 3 and set(first) == {"bytes", "mtime_ns"}
    path.write_bytes(b"{}\n{}\n")
    assert batch.fingerprint(path)["bytes"] == 6


def test_write_json_replaces_the_file_and_leaves_no_temporary(tmp_path: Path) -> None:
    path = tmp_path / "out.checkpoint.json"
    batch._write_json(path, {"done": 1})
    batch._write_json(path, {"done": 2})
    assert json.loads(path.read_text(encoding="utf-8")) == {"done": 2}
    assert [p.name for p in tmp_path.iterdir()] == ["out.checkpoint.json"]


def test_visible_types_default_and_also_redact() -> None:
    assert batch.visible_types(None) == OFF_BY_DEFAULT
    assert batch.visible_types(" age , ") == OFF_BY_DEFAULT - {EntityType.AGE}
    assert batch.visible_types("AGE,OCCUPATION,EMPLOYER") == frozenset()


def test_also_redact_only_takes_types_that_are_off_by_default() -> None:
    with pytest.raises(SystemExit, match="not in"):
        batch.visible_types("PHONE")


@pytest.mark.parametrize(
    ("value", "plain"),
    [
        (None, None),
        ("x", "x"),
        (3, 3),
        (2.5, 2.5),
        (True, True),
        (dt.datetime(2025, 2, 3), "2025-02-03"),  # Excel's midnight is a plain date
        (dt.datetime(2025, 2, 3, 9, 30), "2025-02-03T09:30:00"),
        (dt.date(2025, 2, 3), "2025-02-03"),
        (dt.time(9, 30), "09:30:00"),
    ],
)
def test_cell_values_become_json_values(value: object, plain: object) -> None:
    assert batch._plain(value) == plain


def test_cell_text_of_an_empty_cell_is_empty() -> None:
    assert batch._text(None) == "" and batch._text(12) == "12"


def test_jsonl_patient_field_cannot_be_a_text_field() -> None:
    with pytest.raises(SystemExit, match="cannot also be a text field"):
        batch.JsonlFormat(["text", "mrn"], patient="mrn")


def test_jsonl_patient_value_must_be_a_single_value() -> None:
    fmt = batch.JsonlFormat(["text"], patient="mrn")
    assert fmt.patient_value({"mrn": "88-41207"}) == "88-41207"
    assert fmt.patient_value({"text": "no number"}) is None
    with pytest.raises(SystemExit, match="list or an object"):
        fmt.patient_value({"mrn": ["88-41207"]})


def test_jsonl_set_patient_only_replaces_a_present_field() -> None:
    fmt = batch.JsonlFormat(["text"], patient="mrn")
    assert fmt.set_patient({"mrn": "88-41207", "text": "t"}, "P-1") == {"mrn": "P-1", "text": "t"}
    assert fmt.set_patient({"text": "t"}, "P-1") == {"text": "t"}


def test_jsonl_write_never_adds_a_missing_text_field() -> None:
    fmt = batch.JsonlFormat(["text", "comment"])
    line = fmt.write({"id": 1, "text": "Amina"}, ["[NAME]", ""])
    assert json.loads(line) == {"id": 1, "text": "[NAME]"} and line.endswith("\n")


def test_copied_date_fields_are_refused_beside_shifted_dates() -> None:
    batch.refuse_copied_dates({"ward": ["A", "B"]})
    with pytest.raises(SystemExit, match="look like dates"):
        batch.refuse_copied_dates({"visit": ["03/02/2025", "12/12/2024"], "ward": ["A"]})

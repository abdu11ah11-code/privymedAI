"""Excel (.xlsx) input and output for privymed-batch (PKLI Phase 1). Regex system, synthetic."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from privymed import batch

openpyxl = pytest.importorskip("openpyxl")

ROWS = [
    ["Amina Khan", "Seen on 03/02/2025, call 0300-5550123 if worse. Ünïcode 😀.", 11.2, None],
    ["Bilal Ahmed", None, 9, dt.datetime(2024, 5, 1, 8, 30)],
    ["Amina Khan", "Stable. Review with MRN 88-41207 next week please.", 12.0, True],
    [None, "No identifiers in this one at all, just a plain note.", 10.5, False],
    ["Sara Malik", "Email zara.q@example.com about the follow-up visit.", 13.1, None],
]


def xlsx(tmp_path: Path) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["patient_name", "clinical_note", "hb", "seen_at"])
    for row in ROWS:
        ws.append(row)
    path = tmp_path / "in.xlsx"
    wb.save(path)
    return path


def run(tmp_path: Path, src: Path, *extra: str) -> dict[str, object]:
    out = tmp_path / "out.xlsx"
    argv = ["--input", str(src), "--output", str(out), "--system", "regex", "--chunk", "2"]
    return batch.run_job(batch.parser().parse_args([*argv, *extra]))


def read(path: Path) -> list[list[object]]:
    wb = openpyxl.load_workbook(path, read_only=True)
    rows = [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    wb.close()
    return rows


def test_xlsx_round_trip_with_auto_columns(tmp_path: Path) -> None:
    report = run(tmp_path, xlsx(tmp_path))
    rows = read(tmp_path / "out.xlsx")
    assert rows[0] == ["patient_name", "clinical_note", "hb", "seen_at"]
    assert [r[0] for r in rows[1:]] == ["[PATIENT]", "[PATIENT]", "[PATIENT]", None, "[PATIENT]"]
    note = str(rows[1][1])
    assert "0300-5550123" not in note and "Ünïcode 😀" in note
    assert rows[2][1] is None  # empty cells stay empty
    assert [r[2] for r in rows[1:]] == [11.2, 9, 12.0, 10.5, 13.1]  # numbers keep their type
    assert rows[3][3] is True and rows[2][3] == "[DATE]T08:30:00"  # ISO text, date redacted
    # booleans and numbers in a checked column keep their type; only text is redacted
    assert report["column_policy"] == {
        "patient_name": "cell:PATIENT",
        "clinical_note": "text",
        "hb": "keep",
        "seen_at": "text",  # unknown header, words in cells ("True"): checked, fail safe
    }
    assert not (tmp_path / "out.xlsx.part.jsonl").exists()


def test_xlsx_resume_gives_the_same_workbook(tmp_path: Path) -> None:
    src = xlsx(tmp_path)
    full = tmp_path / "full"
    full.mkdir()
    run(full, src)
    run(tmp_path, src, "--max-chunks", "1")
    assert not (tmp_path / "out.xlsx").exists()  # written only when the job finishes
    run(tmp_path, src, "--resume")
    assert read(tmp_path / "out.xlsx") == read(full / "out.xlsx")


def test_xlsx_needs_xlsx_output(tmp_path: Path) -> None:
    src = xlsx(tmp_path)
    args = ["--input", str(src), "--output", str(tmp_path / "out.csv"), "--system", "regex"]
    with pytest.raises(SystemExit, match="xlsx output"):
        batch.run_job(batch.parser().parse_args(args))


def test_xlsx_text_starting_with_equals_stays_text(tmp_path: Path) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["code", "remark"])
    ws.append([1, "placeholder"])
    ws["B2"].value = "=SUM(A1) is not a formula here, says the synthetic note"
    ws["B2"].data_type = "s"  # stored as text in the input too
    src = tmp_path / "in.xlsx"
    wb.save(src)
    run(tmp_path, src)
    out = openpyxl.load_workbook(tmp_path / "out.xlsx")  # not read-only: see data types
    cell = out.worksheets[0]["B2"]
    assert cell.data_type == "s" and str(cell.value).startswith("=SUM")

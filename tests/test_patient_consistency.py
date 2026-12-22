"""One patient, one set of invented values and one date shift (launch plan 3.4)."""

from __future__ import annotations

import csv
import datetime as dt
import json
import random
from pathlib import Path
from typing import Any

import pytest

from privymed import batch
from privymed.batch_columns import auto_action
from privymed.redaction import Redactor, SurrogateGenerator
from privymed.redaction.patient import patient_number, patient_secret
from privymed.redaction.pseudonym import KEY_ENV, code
from privymed.schema import EntityType, Span

E = EntityType
KEY = b"test key, not a secret"
A = patient_secret(KEY, "mrn-1")
B = patient_secret(KEY, "mrn-2")

VALUES = [
    (E.PATIENT, "Ayesha Khan"),
    (E.PATIENT, "Khan"),
    (E.STAFF, "Dr. Imran Malik"),
    (E.PHONE, "0300-1234567"),
    (E.CNIC, "35202-1234567-8"),
    (E.ID, "MRN-448210"),
    (E.EMAIL, "ayesha.khan@example.org"),
    (E.ADDRESS, "House 4, Street 9, Gulberg, Lahore"),
    (E.HOSPITAL, "Margalla Teaching Hospital"),
    (E.LOCATION, "Sahiwal"),
    (E.GOV_ID, "AB1234567"),
    (E.DATE, "05/03/2024"),
]


@pytest.fixture(autouse=True)
def _key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(KEY_ENV, KEY.decode())


def fakes(secret: bytes | None, values: list[tuple[EntityType, str]]) -> dict[str, str | None]:
    g = SurrogateGenerator(secret=secret, avoid=values)
    return {v: g.surrogate(label, v) for label, v in values}


def test_same_values_in_any_order_and_any_subset() -> None:
    rng = random.Random(3)
    drawn = changed = 0
    for n in range(40):
        secret = patient_secret(KEY, str(n))
        full = fakes(secret, VALUES)
        assert all(full.values())
        for _ in range(5):
            part = rng.sample(VALUES, rng.randint(1, len(VALUES)))
            for v, new in fakes(secret, part).items():
                drawn += 1
                changed += new != full[v]
    assert drawn > 1000 and changed <= drawn * 0.01  # only the documented safety redraws


def test_another_patient_or_key_gets_other_values() -> None:
    mine = fakes(A, VALUES)
    for other in (B, patient_secret(b"another key, not secret", "mrn-1")):
        theirs = fakes(other, VALUES)
        same = [v for v in mine if mine[v] == theirs[v]]
        assert len(same) <= 1  # a small pool (cities) may repeat by chance


def test_consistency_never_beats_safety() -> None:
    """If the usual fake name is a real word of a note, that note gets another one."""
    usual = fakes(A, [(E.PATIENT, "Khan")])["Khan"]
    assert usual is not None
    with_clash = fakes(A, [(E.PATIENT, "Khan"), (E.STAFF, f"Dr. {usual}")])
    assert with_clash["Khan"] not in (None, usual)


def test_blank_patient_shares_nothing() -> None:
    assert patient_secret(KEY, patient_number(None)) is None
    assert patient_secret(KEY, patient_number("  ")) is None
    assert patient_number(42.0) == patient_number(42) == patient_number(" 42 ") == "42"


def test_label_mode_shifts_dates_only_with_a_patient() -> None:
    text = "Khan 2024-03-05"
    spans = [Span(start=0, end=4, label=E.PATIENT), Span(start=5, end=15, label=E.DATE)]
    redactor = Redactor("label", shift_dates=True)
    out = redactor.redact(text, spans, A).text
    assert out.startswith("[PATIENT] ") and out[10:] != "2024-03-05"
    dt.date.fromisoformat(out[10:])
    assert redactor.redact(text, spans).text == "[PATIENT] [DATE]"
    with pytest.raises(ValueError, match="mask"):
        Redactor("mask", shift_dates=True)


def test_declared_date_order_is_strict() -> None:
    dmy = SurrogateGenerator(secret=A, day_first=True)
    mdy = SurrogateGenerator(secret=A, day_first=False)
    assert dmy.surrogate(E.DATE, "03/25/2024") is None  # not a day-first date
    assert mdy.surrogate(E.DATE, "03/25/2024") is not None
    first, second = dmy.surrogate(E.DATE, "05/03/2024"), dmy.surrogate(E.DATE, "2024-03-05")
    assert first and second
    assert dt.datetime.strptime(first, "%d/%m/%Y").date() == dt.date.fromisoformat(second)


def test_time_of_day_is_kept() -> None:
    out = SurrogateGenerator(secret=A).surrogate(E.DATE, "2024-03-05T14:30:00")
    assert out is not None and out.endswith("T14:30:00") and not out.startswith("2024-03-05")


# ------------------------------------------------------------------ the batch tool
ROWS = [
    {"mrn": "MRN-1", "visit": "2024-03-05", "note": "Pt Ayesha Khan seen on 05/03/2024."},
    {"mrn": "MRN-2", "visit": "2024-03-05", "note": "Pt Ayesha Khan seen on 05/03/2024."},
    {"mrn": "mrn-1 ", "visit": "2024-03-19", "note": "Pt Ayesha Khan seen on 19/03/2024."},
    {"mrn": "", "visit": "2024-03-19", "note": "Pt Ayesha Khan seen on 19/03/2024."},
]


def job(tmp_path: Path, *extra: str, name: str = "out.csv") -> tuple[list[dict[str, str]], Any]:
    src = tmp_path / "in.csv"
    if not src.exists():
        with src.open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, ["mrn", "visit", "note"])
            w.writeheader()
            w.writerows(ROWS)
    argv = ["--input", str(src), "--output", str(tmp_path / name), "--system", "regex_v2"]
    report = batch.run_job(batch.parser().parse_args([*argv, "--patient-field", "mrn", *extra]))
    if report.get("stopped_early"):
        return [], report
    with (tmp_path / name).open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh)), report


def days(a: str, b: str) -> int:
    return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days


def note_date(note: str) -> dt.date:
    return dt.datetime.strptime(note.rstrip(".").split()[-1], "%d/%m/%Y").date()


def test_surrogate_job_is_consistent_per_patient(tmp_path: Path) -> None:
    rows, report = job(tmp_path, "--mode", "surrogate")
    one, two, one_again, unknown = rows
    assert one["mrn"] == one_again["mrn"] == code(KEY, E.ID, "mrn-1") != two["mrn"]
    assert unknown["mrn"] == ""
    name = one["note"].split(" seen")[0]
    assert "Ayesha" not in name and "Khan" not in name
    assert one_again["note"].startswith(name) and not two["note"].startswith(name)
    assert days(one["visit"], one_again["visit"]) == 14
    assert note_date(one["note"]) == dt.date.fromisoformat(one["visit"])  # table and note agree
    assert note_date(one_again["note"]) == dt.date.fromisoformat(one_again["visit"])
    assert report["records_without_patient"] == 1
    assert report["dates"] == {"shifted": 8, "not_shifted_labelled": 0}
    assert "MRN-1" not in json.dumps(report)


@pytest.mark.parametrize("mode", ["label", "pseudonym"])
def test_shift_dates_with_labels_or_codes(tmp_path: Path, mode: str) -> None:
    rows, report = job(tmp_path, "--mode", mode, "--shift-dates")
    one, _, one_again, unknown = rows
    assert "[PATIENT" in one["note"] and days(one["visit"], one_again["visit"]) == 14
    assert one["visit"] != ROWS[0]["visit"]
    assert unknown["visit"].startswith("[DATE")  # no patient number: no shift to share
    assert report["dates"] == {"shifted": 6, "not_shifted_labelled": 2}


def test_same_output_with_workers_and_after_a_stop(tmp_path: Path) -> None:
    # Without the row that has no patient number (its values are random by design).
    with (tmp_path / "in.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, ["mrn", "visit", "note"])
        w.writeheader()
        w.writerows(ROWS[:3] * 3)
    opts = ("--mode", "surrogate", "--chunk", "2")
    whole, want = job(tmp_path, *opts)
    assert job(tmp_path, *opts, "--workers", "2", name="w.csv")[0] == whole
    job(tmp_path, *opts, "--max-chunks", "2", name="r.csv")
    resumed, report = job(tmp_path, *opts, "--resume", name="r.csv")
    assert resumed == whole and report["dates"] == want["dates"]


def test_patient_column_is_never_copied(tmp_path: Path) -> None:
    policy = tmp_path / "policy.yaml"
    policy.write_text("columns: {note: text, visit: 'cell:DATE'}\ndefault: keep\n", "utf-8")
    rows, report = job(tmp_path, "--mode", "surrogate", "--column-policy", str(policy))
    assert rows[0]["mrn"].startswith("[ID_")
    assert report["column_policy"]["mrn"] == "patient code"


def test_real_dates_beside_shifted_ones_stop_the_job(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="reveals the shift"):
        job(tmp_path, "--mode", "surrogate", "--columns", "note")  # copies "visit"
    src = tmp_path / "in.jsonl"
    src.write_text(json.dumps({"pid": 1, "seen": "2024-03-05", "text": "ok"}) + "\n", "utf-8")
    argv = ["--input", str(src), "--output", str(tmp_path / "o.jsonl"), "--system", "regex_v2"]
    argv += ["--mode", "surrogate", "--patient-field", "pid"]
    with pytest.raises(SystemExit, match="reveals the shift"):
        batch.run_job(batch.parser().parse_args(argv))


def test_unnamed_date_columns_are_redacted_by_default() -> None:
    assert auto_action("visit", ["2024-03-05", "", "2024-03-19 10:15"]) == "cell:DATE"
    assert auto_action("seen", ["5-Mar-2024", "05/03/24"]) == "cell:DATE"
    assert auto_action("bp", ["120/80", "130/85"]) == "keep"
    assert auto_action("hb", ["12.3", "10.1"]) == "keep"


def test_jsonl_patient_field(tmp_path: Path) -> None:
    src, dst = tmp_path / "in.jsonl", tmp_path / "out.jsonl"
    records = [{"pid": p, "text": "Pt Ayesha Khan seen."} for p in (7, "7", 8)]
    src.write_text("".join(json.dumps(r) + "\n" for r in records), "utf-8")
    argv = ["--input", str(src), "--output", str(dst), "--system", "regex_v2"]
    argv += ["--mode", "surrogate", "--patient-field", "pid"]
    batch.run_job(batch.parser().parse_args(argv))
    out = [json.loads(line) for line in dst.read_text("utf-8").splitlines()]
    assert out[0] == out[1] != out[2] and out[0]["pid"].startswith("[ID_")


def test_excel_dates_are_shifted(tmp_path: Path) -> None:
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    wb.active.append(["mrn", "dob", "ward"])
    wb.active.append([42, dt.datetime(1980, 5, 1), 3])
    wb.active.append([42, dt.datetime(1980, 5, 11), 3])
    wb.save(tmp_path / "in.xlsx")
    argv = ["--input", str(tmp_path / "in.xlsx"), "--output", str(tmp_path / "o.xlsx")]
    argv += ["--system", "regex_v2", "--shift-dates", "--patient-field", "mrn"]
    batch.run_job(batch.parser().parse_args(argv))
    rows = list(openpyxl.load_workbook(tmp_path / "o.xlsx").active.iter_rows(values_only=True))
    assert days(rows[1][1], rows[2][1]) == 10 and rows[1][1] != "1980-05-01"
    assert rows[1][0] == rows[2][0] == code(KEY, E.ID, "42") and rows[1][2] == 3


@pytest.mark.parametrize(
    "extra",
    [
        ("--mode", "label"),
        ("--mode", "mask", "--shift-dates"),
        ("--mode", "surrogate", "--shift-dates"),
        ("--mode", "surrogate", "--seed", "1"),
        ("--mode", "surrogate", "--patient-field", "not_there"),
    ],
)
def test_misleading_options_stop_the_job(tmp_path: Path, extra: tuple[str, ...]) -> None:
    with pytest.raises(SystemExit):
        job(tmp_path, *extra)
    assert not (tmp_path / "out.csv").exists()


def test_patient_job_needs_the_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(KEY_ENV)
    with pytest.raises(SystemExit, match="key"):
        job(tmp_path, "--mode", "surrogate")

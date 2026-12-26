"""privymed-docs helpers: which files are read, the patient list and the shared option checks.

No detector runs here; file names and numbers are synthetic."""

from __future__ import annotations

import argparse
from pathlib import Path

import pytest

from privymed import batch, docs_cli


def test_find_files_reads_supported_types_in_subfolders(tmp_path: Path) -> None:
    (tmp_path / "ward").mkdir()
    for name in ("a.txt", "ward/b.docx", "ward/c.PDF", "photo.png", "~$a.docx", ".hidden.txt"):
        (tmp_path / name).write_bytes(b"x")
    files, skipped = docs_cli.find_files(tmp_path)
    assert [p.relative_to(tmp_path).as_posix() for p in files] == [
        "a.txt",
        "ward/b.docx",
        "ward/c.PDF",
    ]
    assert skipped == 1  # the picture; lock and hidden files are not counted as left out


def test_find_files_takes_one_file_and_refuses_a_missing_path(tmp_path: Path) -> None:
    one = tmp_path / "note.txt"
    one.write_bytes(b"x")
    assert docs_cli.find_files(one) == ([one], 0)
    with pytest.raises(SystemExit, match="not a file or a folder"):
        docs_cli.find_files(tmp_path / "missing")


def test_read_patients_normalises_numbers_and_paths(tmp_path: Path) -> None:
    path = tmp_path / "patients.csv"
    path.write_text("file,patient\nward\\b.docx, MRN 88-41207 \na.txt,42\n", encoding="utf-8-sig")
    assert docs_cli.read_patients(path) == {"ward/b.docx": "mrn 88-41207", "a.txt": "42"}


def test_read_patients_needs_both_columns(tmp_path: Path) -> None:
    path = tmp_path / "patients.csv"
    path.write_text("name,patient\na.txt,1\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="columns file and patient"):
        docs_cli.read_patients(path)


def test_read_patients_refuses_two_patients_for_one_file(tmp_path: Path) -> None:
    path = tmp_path / "patients.csv"
    path.write_text("file,patient\na.txt,1\na.txt,2\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="two different patients"):
        docs_cli.read_patients(path)
    path.write_text("file,patient\na.txt,1\na.txt, 1\n", encoding="utf-8")
    assert docs_cli.read_patients(path) == {"a.txt": "1"}  # the same number twice is fine


def _options(**kw: object) -> argparse.Namespace:
    base = {"shift_dates": False, "mode": "label", "patient_field": None, "seed": None,
            "date_order": "auto"}  # fmt: skip
    return argparse.Namespace(**{**base, **kw})


@pytest.mark.parametrize(
    ("kw", "words"),
    [
        ({"shift_dates": True, "mode": "mask", "patient_field": "mrn"}, "label and pseudonym"),
        ({"shift_dates": True}, "needs the patient"),
        ({"patient_field": "mrn"}, "--mode surrogate or --shift-dates"),
        ({"patient_field": "mrn", "mode": "surrogate", "seed": 7}, "not --seed"),
        ({"date_order": "dmy"}, "only matters when dates are shifted"),
    ],
)
def test_patient_options_that_would_not_do_what_they_seem_are_refused(
    kw: dict[str, object], words: str
) -> None:
    with pytest.raises(SystemExit, match=words):
        batch.check_patient_options(_options(**kw))


@pytest.mark.parametrize(
    "kw",
    [
        {},
        {"patient_field": "mrn", "mode": "surrogate", "date_order": "dmy"},
        {"patient_field": "mrn", "shift_dates": True, "mode": "pseudonym"},
    ],
)
def test_patient_options_that_make_sense_pass(kw: dict[str, object]) -> None:
    batch.check_patient_options(_options(**kw))

"""Unit tests for the per-patient number normaliser and secret (redaction/patient.py)."""

from __future__ import annotations

import pytest

from privymed.redaction.patient import patient_number, patient_secret

KEY = b"k" * 32


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, ""),
        (True, ""),
        (False, ""),
        ("", ""),
        ("   ", ""),
        (42, "42"),
        (42.0, "42"),
        (42.5, "42.5"),
        ("  MRN   0042 ", "mrn 0042"),
        ("Straße-7", "strasse-7"),
    ],
)
def test_patient_number_normalises_case_spaces_and_whole_floats(
    value: object, expected: str
) -> None:
    assert patient_number(value) == expected


def test_blank_number_has_no_secret() -> None:
    assert patient_secret(KEY, "") is None


def test_secret_is_stable_and_32_bytes() -> None:
    first = patient_secret(KEY, "mrn 0042")
    assert first is not None
    assert len(first) == 32
    assert patient_secret(KEY, "mrn 0042") == first


def test_secret_depends_on_key_and_number() -> None:
    base = patient_secret(KEY, "mrn 0042")
    assert patient_secret(b"j" * 32, "mrn 0042") != base
    assert patient_secret(KEY, "mrn 42") != base


def test_numbers_that_normalise_alike_share_a_secret() -> None:
    assert patient_secret(KEY, patient_number(" MRN 0042")) == patient_secret(
        KEY, patient_number("mrn 0042")
    )

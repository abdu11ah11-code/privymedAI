"""Rules for the v2 types (PKLI P2). Hand-written synthetic sentences."""

from __future__ import annotations

from privymed.detectors.regex import RegexDetector
from privymed.detectors.regex_v2 import RegexV2Detector
from privymed.schema import EntityType as E


def found(text: str) -> set[tuple[str, str]]:
    return {(text[s.start : s.end], s.label.value) for s in RegexV2Detector().detect(text)}


def test_shapes() -> None:
    t = (
        "Pay at https://pay.example-hospital.pk/patient/123456. From IP 192.0.2.15. "
        "IBAN PK00 HABB 1234 5678 9012 3456, card 4000 1234 5678 9010, van LEA-1234."
    )
    out = found(t)
    assert ("https://pay.example-hospital.pk/patient/123456", "WEB") in out
    assert ("192.0.2.15", "WEB") in out
    assert ("PK00 HABB 1234 5678 9012 3456", "FINANCIAL") in out
    assert ("4000 1234 5678 9010", "FINANCIAL") in out
    assert ("LEA-1234", "VEHICLE") in out


def test_cues_decide_between_colliding_shapes() -> None:
    out = found("NICOP: 61101-1234567-1  CNIC: 35202-1234567-1  Passport: AB1234567")
    assert ("61101-1234567-1", "GOV_ID") in out and ("35202-1234567-1", "CNIC") in out
    assert ("AB1234567", "GOV_ID") in out


def test_ages_and_words_after_cues() -> None:
    out = found("Age: 72  Occupation: school teacher\nReligion: Christian\nTehsil Depalpur")
    assert {("72", "AGE"), ("school teacher", "OCCUPATION"), ("Christian", "GROUP")} <= out
    assert ("Depalpur", "LOCATION") in out
    assert ("45M", "AGE") in found("Pt: A. Khan | 45M")


def test_dates_and_ids_are_not_plates() -> None:
    out = found("Seen 29-AUG-2020, admission no MRN-2017-623034, link /room/MUS-8780")
    assert not any(label == "VEHICLE" for _, label in out)


def test_v1_regex_is_unchanged() -> None:
    assert RegexDetector().detect("IBAN PK00 HABB 1234 5678 9012 3456") == []
    assert RegexDetector.rules is not RegexV2Detector.rules
    assert E.WEB not in RegexDetector.priority

"""Model v1.1 (launch plan 1.4): regression tests from the owner's synthetic note.

tests/fixtures/owner_test_note_2026-12-06.txt was written by Claude as synthetic test data;
the .redacted.txt next to it is what the v1.0 server app returned (hybrid, label numbered,
all 9 types), downloaded by the owner unchanged. The model spans below are the exact v1.0
RoBERTa output on that note, so the rule tests need no model.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from privymed.api import app as api
from privymed.evaluation.final import preregistered
from privymed.hybrid.fusion import fuse, is_clinical_code, snap_to_words
from privymed.redaction import Mode, Redactor
from privymed.schema import EntityType, Span

E = EntityType
FIXTURES = Path(__file__).parent / "fixtures"
NOTE = (FIXTURES / "owner_test_note_2026-12-06.txt").read_text(encoding="utf-8")
V10_OUTPUT = (FIXTURES / "owner_test_note_2026-12-06.redacted.txt").read_text(encoding="utf-8")
needs_model = pytest.mark.skipif(not api.available("hybrid"), reason="run privymed-onnx-export")


def at(surface: str, label: EntityType, after: str = "") -> Span:
    """The model span covering ``surface``: its first occurrence after the end of ``after``."""
    start = NOTE.index(surface, NOTE.index(after) + len(after) if after else 0)
    return Span(start=start, end=start + len(surface), label=label, source="transformer")


def text_of(spans: list[Span]) -> list[tuple[str, str]]:
    return [(NOTE[s.start : s.end], s.label.value) for s in spans]


# v1.0 RoBERTa output on the note, as observed (start/end inside words).
MAYO = [at("Mayo Hospital Lah", E.HOSPITAL), at("ore", E.ADDRESS, after="Mayo Hospital Lah")]
LEADS = [at("V4", E.ID, after="leads"), at("V", E.ID, after="V4-")]
RUBINA = [at("Rubina j", E.PATIENT, after="handover")]
ICD = [at("ICD-10 E11.9", E.ID)]


def test_mid_word_span_snaps_to_the_whole_word() -> None:  # "Rubina ji" -> "[PATIENT_4]i"
    assert text_of(fuse(NOTE, RUBINA, [])) == [("Rubina ji", "PATIENT")]
    assert snap_to_words(NOTE, RUBINA[0]).end == NOTE.index(" ko subah")


def test_word_split_between_two_labels_becomes_one_span() -> None:
    # "Mayo Hospital Lahore" -> "[HOSPITAL_3][ADDRESS_4]": not whitespace inside a span, but
    # "Lahore" split into "Lah" (HOSPITAL) + "ore" (ADDRESS). Snapping makes both cover
    # "Lahore"; the longer span wins.
    assert text_of(fuse(NOTE, MAYO, [])) == [("Mayo Hospital Lahore", "HOSPITAL")]


def test_ecg_leads_are_not_ids() -> None:  # "V4-V6" -> "[ID_3]-[ID_4]6"
    off = {"code_filter": False, "punct_merge": False}
    assert text_of(fuse(NOTE, LEADS, [], **off)) == [("V4", "ID"), ("V6", "ID")]
    assert fuse(NOTE, LEADS, []) == []


def test_icd10_code_is_not_an_id() -> None:  # "ICD-10 E11.9" -> "([ID_2])"
    assert fuse(NOTE, ICD, []) == []


def test_v10_rules_reproduce_the_bugs() -> None:
    off = {"word_snap": False, "code_filter": False, "punct_merge": False}
    spans = MAYO + LEADS + RUBINA + ICD
    assert text_of(fuse(NOTE, spans, [], **off)) == text_of(sorted(spans, key=lambda s: s.start))


@pytest.mark.parametrize(
    "value",
    ["E11.9", "I21.0", "ICD-10 E11.9", "ICD10: E11.9", "V4", "V6", "V4R", "V4-V6", "V1 - V3"],
)
def test_clinical_code_shapes(value: str) -> None:
    assert is_clinical_code(value, Span(start=0, end=len(value), label=E.ID))


@pytest.mark.parametrize(
    "value",
    # Shapes of real gold IDs in train/dev (none is code-shaped), and this note's IDs.
    ["SCH-2024-118392", "LAB/24/00917", "MR-123456", "AB1234567", "#1234567", "48213-P"],
)
def test_ids_are_not_clinical_codes(value: str) -> None:
    assert not is_clinical_code(value, Span(start=0, end=len(value), label=E.ID))


def test_code_filter_only_touches_ids() -> None:
    assert not is_clinical_code("E11.9", Span(start=0, end=5, label=E.DATE))


def test_final_script_keeps_v10_rules() -> None:
    _, params = preregistered(Path(__file__).resolve().parents[1])["hybrid"]
    assert params["word_snap"] == params["code_filter"] == params["punct_merge"] == "0"


@needs_model
def test_owner_note_end_to_end() -> None:
    from privymed.hybrid.fusion import HybridDetector

    def redact(v11: bool) -> str:
        det = HybridDetector(backend="onnx", word_snap=v11, code_filter=v11, punct_merge=v11)
        spans = det.detect(NOTE)
        return Redactor(mode=Mode.LABEL, indexed=True).redact(NOTE, spans).text

    # v1.0 rules give exactly what the owner downloaded from the app: the bug is in the model
    # output, not in upload, offset conversion or download.
    assert redact(v11=False) == V10_OUTPUT
    v11 = redact(v11=True)
    for fixed in ("leads V4-V6.", "(ICD-10 E11.9)", "at [HOSPITAL_3] in", '"[PATIENT_4] ko subah'):
        assert fixed in v11


# Rule D never moves an edge across punctuation: it only extends between two letters/digits.
PUNCT_CASES = [
    # (text, the span as given, label, the span expected after fusion)
    ("Mrs. Qureshi, aged 56", "Qureshi", E.PATIENT, "Qureshi"),
    ("Mrs. Qureshi, aged 56", "Qures", E.PATIENT, "Qureshi"),
    ("call (0300 5561239) today", "(0300 5561239)", E.PHONE, "(0300 5561239)"),
    ("call (0300 5561239) today", "0300 5561239", E.PHONE, "0300 5561239"),
    ("call (0300 5561239) today", "0300 55612", E.PHONE, "0300 5561239"),
    ("Seen by Ayesha K. today", "Ayesha K.", E.STAFF, "Ayesha K."),  # guide: "." of an initial
    ("Seen by Ayesha K. today", "Ayesha K", E.STAFF, "Ayesha K"),  # D adds no punctuation
    ("Her lab ref is LAB/24/00917.", "LAB/24/00917", E.ID, "LAB/24/00917"),
    ("Her lab ref is LAB/24/00917.", "LAB/24/009", E.ID, "LAB/24/00917"),
    ("Email rubina.qureshi68@example.com.", "rubina.qureshi68@example.com", E.EMAIL,
     "rubina.qureshi68@example.com"),
    ("Email rubina.qureshi68@example.com.", "rubina.qureshi68@example.co", E.EMAIL,
     "rubina.qureshi68@example.com"),
]  # fmt: skip


@pytest.mark.parametrize(("text", "given", "label", "expected"), PUNCT_CASES)
def test_word_snap_never_pulls_in_punctuation(
    text: str, given: str, label: EntityType, expected: str
) -> None:
    start = text.index(given)
    span = Span(start=start, end=start + len(given), label=label, source="transformer")
    assert text[snap_to_words(text, span).start : snap_to_words(text, span).end] == expected
    out = fuse(text, [span], [])
    assert [(text[s.start : s.end], s.label) for s in out] == [(expected, label)]

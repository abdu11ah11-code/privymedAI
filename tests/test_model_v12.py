"""Model v1.2: rule F joins same-type spans split only by punctuation (owner's browser check).

On the public demo (in-browser int8 model), "rubina.qureshi68@example.com" in
tests/fixtures/owner_test_note_2026-12-06.txt came out as "[EMAIL_1].[EMAIL_2]".
"""

from __future__ import annotations

from pathlib import Path

import pytest

from privymed.hybrid.fusion import fuse, merge_punct_split
from privymed.redaction import Mode, Redactor
from privymed.schema import EntityType, Span

E = EntityType
FIXTURES = Path(__file__).parent / "fixtures"
NOTE = (FIXTURES / "owner_test_note_2026-12-06.txt").read_text(encoding="utf-8")
EMAIL = "rubina.qureshi68@example.com"
INT8 = Path("models/onnx/roberta_s7/model.int8.onnx")


def pieces(text: str, label: EntityType, *parts: str) -> list[Span]:
    """Spans for consecutive ``parts`` of ``text`` (each found after the previous one)."""
    out, pos = [], 0
    for part in parts:
        start = text.index(part, pos)
        out.append(Span(start=start, end=start + len(part), label=label, source="transformer"))
        pos = start + len(part)
    return out


def surfaces(text: str, spans: list[Span]) -> list[tuple[str, str]]:
    return [(text[s.start : s.end], s.label.value) for s in spans]


def test_split_email_becomes_one_span() -> None:  # "[EMAIL_1].[EMAIL_2]" on the demo
    split = pieces(NOTE, E.EMAIL, "rubina.qureshi68@example", "com")
    out = fuse(NOTE, split, [], regex_snap=False, regex_add=False)  # as in the browser
    assert surfaces(NOTE, out) == [(EMAIL, "EMAIL")]
    redacted = Redactor(mode=Mode.LABEL, indexed=True).redact(NOTE, out).text
    assert "Email: [EMAIL_1]\n" in redacted


def test_v11_rules_reproduce_the_split() -> None:
    split = pieces(NOTE, E.EMAIL, "rubina.qureshi68@example", "com")
    out = fuse(NOTE, split, [], regex_snap=False, regex_add=False, punct_merge=False)
    assert surfaces(NOTE, out) == [("rubina.qureshi68@example", "EMAIL"), ("com", "EMAIL")]


@pytest.mark.parametrize(
    ("text", "label", "parts", "joined"),
    [
        ("Ref LAB/24/00917 sent", E.ID, ("LAB", "24/00917"), "LAB/24/00917"),
        ("MRN SCH-2024-118392 noted", E.ID, ("SCH-2024", "118392"), "SCH-2024-118392"),
        ("Mail a.b@site.org now", E.EMAIL, ("a.b", "site.org"), "a.b@site.org"),
        ("Seen on 5/11/2024 by", E.DATE, ("5/11", "2024"), "5/11/2024"),
        ("Patient Ali Qureshi-Khan seen", E.PATIENT, ("Ali Qureshi", "Khan"), "Ali Qureshi-Khan"),
    ],
)
def test_merges_across_each_separator(
    text: str, label: EntityType, parts: tuple[str, ...], joined: str
) -> None:
    out = merge_punct_split(text, pieces(text, label, *parts))
    assert surfaces(text, out) == [(joined, label.value)]
    assert out[0].source == "hybrid:punct_merge"


@pytest.mark.parametrize(
    ("text", "label_a", "label_b", "parts"),
    [
        ("Dr. K. Siddiqui", E.STAFF, E.STAFF, ("K.", "Siddiqui")),  # gap has whitespace
        ("Ali, Sara", E.PATIENT, E.PATIENT, ("Ali", "Sara")),  # "," is not a join character
        ("0300-1234567/ali@x.com", E.PHONE, E.EMAIL, ("0300-1234567", "ali@x.com")),  # types differ
        ("Kiani", E.STAFF, E.STAFF, ("K", "iani")),  # no gap: left to rule D
    ],
)
def test_does_not_merge(
    text: str, label_a: EntityType, label_b: EntityType, parts: tuple[str, str]
) -> None:
    a = pieces(text, label_a, parts[0])[0]
    b = Span(
        start=text.index(parts[1], a.end),
        end=text.index(parts[1], a.end) + len(parts[1]),
        label=label_b,
        source="transformer",
    )
    assert surfaces(text, merge_punct_split(text, [a, b])) == surfaces(text, [a, b])


def test_merged_ecg_leads_are_still_dropped() -> None:
    leads = pieces(NOTE, E.ID, "V4", "V6")
    assert surfaces(NOTE, fuse(NOTE, leads, [], code_filter=False)) == [("V4-V6", "ID")]
    assert fuse(NOTE, leads, []) == []


@pytest.mark.skipif(not INT8.is_file(), reason="run privymed-onnx-export")
def test_owner_note_in_browser_configuration() -> None:
    """The demo's system (int8, no regex rules) gives one email span with rule F, two without."""
    from privymed.hybrid.fusion import HybridDetector

    def emails(merge: bool) -> list[str]:
        det = HybridDetector(
            backend="onnx-int8", regex_snap=False, regex_add=False, punct_merge=merge
        )
        return [NOTE[s.start : s.end] for s in det.detect(NOTE) if s.label is E.EMAIL]

    assert emails(merge=False) == ["rubina.qureshi68@example", "com"]
    assert emails(merge=True) == [EMAIL]

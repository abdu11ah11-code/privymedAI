"""Hybrid v2 mode (PKLI P3): rule G and the v2 structured types. Spans built by hand."""

from __future__ import annotations

from privymed.hybrid.fusion import fuse
from privymed.schema import EntityType as E
from privymed.schema import Span

TEXT = "NICOP: 61101-1234567-1 and IBAN PK00 HABB 1234 5678 9012 3456."


def sp(a: int, b: int, label: E, source: str = "x") -> Span:
    return Span(start=a, end=b, label=label, source=source)


def test_rule_g_relabels_a_cnic_shaped_nicop() -> None:
    model = [sp(7, 22, E.CNIC)]
    regex = [sp(7, 22, E.GOV_ID)]
    assert [s.key for s in fuse(TEXT, model, regex, v2=True)] == [(7, 22, E.GOV_ID)]
    assert [s.key for s in fuse(TEXT, model, regex)] == [(7, 22, E.CNIC)]  # v1: unchanged


def test_v2_adds_missed_structured_v2_spans() -> None:
    iban = sp(32, 61, E.FINANCIAL)
    assert TEXT[32:61] == "PK00 HABB 1234 5678 9012 3456"
    assert [s.key for s in fuse(TEXT, [], [iban], v2=True)] == [iban.key]
    assert fuse(TEXT, [], [iban]) == []  # v1 adds only the v1 structured types


def test_rule_g_leaves_names_alone() -> None:
    text = "Pt Amina Khan"
    model = [sp(3, 13, E.PATIENT)]
    regex = [sp(3, 13, E.PATIENT)]
    assert [s.key for s in fuse(text, model, regex, v2=True)] == [(3, 13, E.PATIENT)]


def test_rule_h_splits_two_group_values() -> None:
    text = "Religion/Sect: Christian / Shia"
    model = [sp(15, 31, E.GROUP)]
    out = [s.key for s in fuse(text, model, [], v2=True)]
    assert out == [(15, 24, E.GROUP), (27, 31, E.GROUP)]
    assert [s.key for s in fuse(text, model, [])] == [(15, 31, E.GROUP)]  # v1 unchanged


def test_rule_g_does_not_turn_an_address_into_an_age() -> None:
    text = "Flat 4F, Gulberg III, Lahore"
    model = [sp(0, 28, E.ADDRESS)]
    regex = [sp(5, 7, E.AGE)]  # "4F" looks like an age glued to a sex letter
    assert [s.key for s in fuse(text, model, regex, v2=True)] == [(0, 28, E.ADDRESS)]


def test_rule_g_needs_the_regex_span_to_cover_the_model_span() -> None:
    text = "Ref 61101-1234567-1 and more words"
    model = [sp(0, 34, E.ID)]  # a long wrong model span
    regex = [sp(4, 19, E.GOV_ID)]
    assert [s.key for s in fuse(text, model, regex, v2=True)] == [(0, 34, E.ID)]

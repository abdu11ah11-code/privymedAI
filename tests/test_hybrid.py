"""Hybrid fusion rules (pure function, no model needed)."""

from __future__ import annotations

from privymed.hybrid.fusion import fuse
from privymed.schema import EntityType, Span

E = EntityType


def s(a: int, b: int, label: EntityType, src: str = "m") -> Span:
    return Span(start=a, end=b, label=label, source=src, score=0.9)


def keys(spans: list[Span]) -> list[tuple[int, int, EntityType]]:
    return [x.key for x in spans]


TEXT = "Reply Y to confirm. Dr. Imran Ali, email ali.khan@gmail.com, MRN 123456."
#       0         1         2         3         4         5         6         7
# "Y" 6:7, "Imran Ali" 24:33, email 41:59, "123456" 65:71


def test_name_filter_drops_single_letter_names_only() -> None:
    model = [s(6, 7, E.STAFF), s(24, 33, E.STAFF)]
    assert keys(fuse(TEXT, model, [], regex_snap=False, regex_add=False)) == [(24, 33, E.STAFF)]
    kept = fuse(TEXT, model, [], name_filter=False, regex_snap=False, regex_add=False)
    assert len(kept) == 2


def test_regex_snap_takes_regex_boundaries_for_structured_types() -> None:
    model = [s(41, 52, E.EMAIL)]  # truncated email
    regex = [s(41, 59, E.EMAIL, "regex")]
    out = fuse(TEXT, model, regex, regex_add=False)
    assert keys(out) == [(41, 59, E.EMAIL)] and out[0].source == "hybrid:regex_snap"
    assert out[0].score == 0.9  # model confidence is kept


def test_regex_snap_never_changes_names() -> None:
    model = [s(24, 30, E.STAFF)]
    regex = [s(24, 33, E.STAFF, "regex")]
    assert keys(fuse(TEXT, model, regex, regex_add=False)) == [(24, 30, E.STAFF)]


def test_regex_add_only_fills_gaps_for_structured_types() -> None:
    regex = [s(65, 71, E.ID, "regex"), s(24, 33, E.STAFF, "regex")]
    out = fuse(TEXT, [], regex)
    assert keys(out) == [(65, 71, E.ID)] and out[0].source == "hybrid:regex_add"


def test_regex_add_does_not_override_model_span() -> None:
    model = [s(60, 71, E.ID)]  # model covers "MRN 123456" region differently
    regex = [s(65, 71, E.ID, "regex")]
    out = fuse(TEXT, model, regex, regex_snap=False)
    assert keys(out) == [(60, 71, E.ID)]


def test_two_model_spans_snapped_to_one_regex_span_are_deduplicated() -> None:
    model = [s(41, 48, E.EMAIL), s(49, 59, E.EMAIL)]
    regex = [s(41, 59, E.EMAIL, "regex")]
    assert keys(fuse(TEXT, model, regex)) == [(41, 59, E.EMAIL)]


def test_output_is_sorted_and_non_overlapping() -> None:
    model = [s(65, 71, E.ID), s(24, 33, E.STAFF), s(41, 59, E.EMAIL)]
    out = fuse(TEXT, model, [s(41, 59, E.EMAIL, "regex")])
    assert [x.start for x in out] == sorted(x.start for x in out)
    assert all(not a.overlaps(b) for i, a in enumerate(out) for b in out[i + 1 :])


def test_name_filter_keeps_single_letter_fragments_inside_words() -> None:
    text = "Appointment with Kiani on Monday. Reply Y to confirm."
    model = [s(17, 18, E.STAFF), s(18, 22, E.STAFF), s(40, 41, E.STAFF)]  # "K", "iani", "Y"
    out = fuse(text, model, [], regex_snap=False, regex_add=False)
    assert [text[x.start : x.end] for x in out] == ["K", "iani"]  # only standalone "Y" dropped

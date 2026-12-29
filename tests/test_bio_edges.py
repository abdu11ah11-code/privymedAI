"""Edge cases of the word-level span <-> BIO conversion (synthetic strings only)."""

from __future__ import annotations

import pytest

from privymed.bio import AlignmentError, bio_to_spans, spans_to_bio, tokenize
from privymed.schema import EntityType, Span


def test_empty_text_has_no_tokens_tags_or_spans() -> None:
    assert tokenize("") == []
    assert tokenize("   \n\t") == []
    assert spans_to_bio([], []) == []
    assert bio_to_spans([], []) == []


def test_tokens_and_tags_of_different_length_are_refused() -> None:
    with pytest.raises(ValueError, match="differ in length"):
        bio_to_spans(tokenize("a b"), ["O"])


def test_a_span_over_whitespace_only_covers_no_token() -> None:
    text = "a   b"
    with pytest.raises(AlignmentError, match="covers no token"):
        spans_to_bio(tokenize(text), [Span(start=1, end=4, label=EntityType.DATE)])


def test_spans_given_out_of_order_are_tagged_by_position() -> None:
    text = "x 12 y 34"
    spans = [Span(start=7, end=9, label=EntityType.ID), Span(start=2, end=4, label=EntityType.DATE)]
    assert spans_to_bio(tokenize(text), spans) == ["O", "B-DATE", "O", "B-ID"]


def test_decoded_spans_carry_the_given_source() -> None:
    tokens = tokenize("a b")
    (span,) = bio_to_spans(tokens, ["B-PHONE", "I-PHONE"], source="seqeval-check")
    assert span.range == (0, 3) and span.label is EntityType.PHONE
    assert span.source == "seqeval-check"

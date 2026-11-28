"""Hybrid detector: RoBERTa predictions refined by deterministic rules (Milestone 6).

Every rule is motivated by a dev error analysis finding (reports/analysis/dev_errors.json)
and can be switched off for ablation:

A ``name_filter``  Drop PATIENT/STAFF spans with fewer than 2 letters that stand alone (no
                   letter on either side). Dev: 129 of RoBERTa's 146 spurious predictions were
                   the "Y" in "Reply Y to confirm" (an unseen SMS template) tagged as STAFF.
                   No gold name in train (17,741) or dev has fewer than 2 letters. Revised once
                   on dev: the first version also dropped in-word fragments of real names.
B ``regex_snap``   For structured types (EMAIL, PHONE, CNIC, ID, DATE), when a regex span
                   overlaps a model span of the same type, use the regex boundaries. Dev:
                   RoBERTa had 5 EMAIL boundary errors; regex precision on these types is ~1.0.
C ``regex_add``    Add regex spans of structured types that no model span overlaps — a
                   safety net for formats the model missed (0 such misses on dev, so its
                   value must be measured on test-OOD, not assumed).

Name/role decisions (PATIENT vs STAFF) are left to the model: regex is weaker there.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from privymed.detectors.base import Detector
from privymed.detectors.regex import RegexDetector
from privymed.detectors.transformer import DEFAULT_CHECKPOINT, TransformerDetector
from privymed.schema import EntityType, Span

E = EntityType
STRUCTURED = frozenset({E.EMAIL, E.PHONE, E.CNIC, E.ID, E.DATE})
NAMES = frozenset({E.PATIENT, E.STAFF})
MIN_NAME_LETTERS = 2


def _implausible_standalone_name(text: str, span: Span) -> bool:
    """A PATIENT/STAFF span with < 2 letters that is a standalone token (e.g. "Reply Y").

    Single-letter fragments *inside* a word ("K" of "Kiani", pieces of "BHATTI") are kept:
    they are parts of real names, and dropping them leaked 9 extra characters on dev (first
    version of rule A). Only isolated letters are removed.
    """
    if span.label not in NAMES:
        return False
    if sum(c.isalpha() for c in text[span.start : span.end]) >= MIN_NAME_LETTERS:
        return False
    before = text[span.start - 1] if span.start > 0 else ""
    after = text[span.end] if span.end < len(text) else ""
    return not (before.isalpha() or after.isalpha())


def fuse(
    text: str,
    model: Sequence[Span],
    regex: Sequence[Span],
    name_filter: bool = True,
    regex_snap: bool = True,
    regex_add: bool = True,
) -> list[Span]:
    """Combine model and regex spans for one document (pure function, easy to test)."""
    out: list[Span] = []
    for m in model:
        if name_filter and _implausible_standalone_name(text, m):
            continue
        if regex_snap and m.label in STRUCTURED:
            match = next((r for r in regex if r.label is m.label and r.overlaps(m)), None)
            if match is not None:
                out.append(
                    match.model_copy(update={"score": m.score, "source": "hybrid:regex_snap"})
                )
                continue
        out.append(m.model_copy(update={"source": "hybrid:model"}))
    if regex_add:
        for r in regex:
            if r.label in STRUCTURED and not any(r.overlaps(o) for o in out):
                out.append(r.model_copy(update={"source": "hybrid:regex_add"}))
    # Snapping can make two model spans collapse onto one regex span: keep each range once,
    # and resolve any remaining overlap in favour of the longer span.
    out.sort(key=lambda s: (-(s.end - s.start), s.start))
    kept: list[Span] = []
    for s in out:
        if not any(s.overlaps(k) for k in kept):
            kept.append(s)
    return sorted(kept, key=lambda s: s.start)


class HybridDetector(Detector):
    """Transformer + regex fusion. Batch-capable (the transformer dominates the cost)."""

    name = "hybrid"
    prefers_batch = True

    def __init__(
        self,
        checkpoint: str = str(DEFAULT_CHECKPOINT),
        name_filter: bool = True,
        regex_snap: bool = True,
        regex_add: bool = True,
        batch_size: int = 32,
    ) -> None:
        self.model = TransformerDetector(checkpoint, batch_size=batch_size)
        self.batch_size = batch_size
        self.regex = RegexDetector()
        self.rules = {"name_filter": name_filter, "regex_snap": regex_snap, "regex_add": regex_add}

    def _detect(self, text: str) -> list[Span]:
        return self._fuse_one(text, self.model.detect(text))

    def _fuse_one(self, text: str, model_spans: Sequence[Span]) -> list[Span]:
        return fuse(text, model_spans, self.regex.detect(text), **self.rules)

    def detect_batch(self, texts: Sequence[str]) -> list[list[Span]]:
        return [
            self.detect_from(text, spans)
            for text, spans in zip(texts, self.model.detect_batch(texts), strict=True)
        ]

    def detect_from(self, text: str, model_spans: Sequence[Span]) -> list[Span]:
        """Fuse with precomputed model spans (used by batching and ablations)."""
        from privymed.schema import span_sort_key, validate_spans_against_text

        spans = self._fuse_one(text, model_spans)
        validate_spans_against_text(text, spans)
        return sorted(spans, key=span_sort_key)

    def config(self) -> dict[str, Any]:
        return {
            "rules": self.rules,
            "model": self.model.config(),
            "min_name_letters": MIN_NAME_LETTERS,
        }

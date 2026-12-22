"""Redaction engine (Milestone 7): replace detected spans, keep every other character.

Three modes:

``mask``       every character of an entity becomes ``mask_char`` ("Ayesha Khan" ->
               "███████████"); line breaks inside a span (every character that
               ``str.splitlines`` splits on) are kept. The output has the same length in
               code points as the input, so all offsets stay valid — at the cost of
               revealing each entity's length.
``label``      the entity becomes its type in brackets: "[PATIENT]". With ``indexed=True``
               repeated values share a number ("[PATIENT_1]" ... "[PATIENT_1]", "[STAFF_1]"),
               so a reader can still tell people apart. Matching is on the exact
               (case- and whitespace-normalised) value: "Ayesha Khan" and "Khan" get
               different numbers.
               With ``shift_dates`` and a patient secret, dates move by the patient's shift
               instead of becoming a label.
``surrogate``  a realistic fake value of the same type (``surrogates.SurrogateGenerator``).
               If no safe surrogate exists (an unparseable date, a span that mixes types)
               the span falls back to its label — never to the original text.

Guarantees (property-tested in ``tests/test_redaction.py``):

* every character outside the (merged) spans is copied unchanged and in order;
* mask: every character of a span except line breaks becomes ``mask_char``;
* label: a span becomes ``[LABEL]`` / ``[LABEL_n]`` (if the original text already *is* that
  label, the output equals the input there — nothing is revealed);
* surrogate: a span becomes a fake value different from the original, or a label;
* ``Replacement`` records map each original range to its range in the output.

Overlapping predictions (allowed for systems, not for gold) are merged into their union:
when two systems or two windows disagree, redacting more is the privacy-safe choice. The
merged span takes the label of its longest member (ties: earliest start, then label name,
so the result does not depend on input order). In surrogate mode a merge of *different*
labels always falls back to a label: a type-specific surrogate keeps the characters it
does not own (a name surrogate keeps digits), so applying one to the union would leak the
other entity (review M7-C1). Adjacent spans are not merged.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from privymed.redaction.surrogates import SurrogateGenerator
from privymed.schema import EntityType, Span, validate_spans_against_text

MASK_CHAR = "█"  # █ full block: cannot be confused with normal text
# Line boundaries of str.splitlines: kept so masked text keeps its line structure.
_KEEP_IN_MASK = frozenset("\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029")


class Mode(StrEnum):
    MASK = "mask"
    LABEL = "label"
    SURROGATE = "surrogate"


@dataclass(frozen=True, slots=True)
class Replacement:
    """One replaced span: original offsets, output offsets, label and how it was replaced."""

    start: int
    end: int
    new_start: int
    new_end: int
    label: EntityType
    method: str  # "mask" | "label" | "surrogate" | "label_fallback"


@dataclass(frozen=True, slots=True)
class RedactionResult:
    text: str
    mode: Mode
    replacements: tuple[Replacement, ...]
    merged: int = 0  # input spans absorbed into another by overlap merging
    counts: dict[str, int] = field(default_factory=dict)  # replacements per label

    def summary(self) -> dict[str, object]:
        """Counts only — safe to log (no text, no surface strings)."""
        methods = Counter(r.method for r in self.replacements)
        return {
            "mode": self.mode.value,
            "replaced": len(self.replacements),
            "merged": self.merged,
            "by_label": dict(self.counts),
            "by_method": dict(methods),
        }


def merge_spans(spans: Iterable[Span]) -> tuple[list[Span], int]:
    """Union of overlapping spans; the merged span takes its longest member's label.

    Returns the merged, sorted spans and how many input spans were absorbed.
    """
    groups = _merge_groups(spans)
    return [g[0] for g in groups], sum(g[2] for g in groups)


def _merge_groups(spans: Iterable[Span]) -> list[tuple[Span, bool, int]]:
    """(merged span, members had different labels, members absorbed) per group."""
    ordered = sorted(spans, key=lambda s: (s.start, -s.end, s.label.value))
    groups: list[list[Span]] = []
    for s in ordered:
        if groups and s.start < max(m.end for m in groups[-1]):
            groups[-1].append(s)
        else:
            groups.append([s])
    out = []
    for g in groups:
        start, end = g[0].start, max(m.end for m in g)
        longest = min(g, key=lambda m: (-(m.end - m.start), m.start, m.label.value))
        mixed = len({m.label for m in g}) > 1
        out.append((Span(start=start, end=end, label=longest.label), mixed, len(g) - 1))
    return out


class Redactor:
    """Applies one redaction mode. Create one per document for independent surrogates."""

    def __init__(
        self,
        mode: Mode | str = Mode.LABEL,
        *,
        mask_char: str = MASK_CHAR,
        indexed: bool = False,
        seed: int | None = None,
        shift_dates: bool = False,
        day_first: bool | None = None,
    ) -> None:
        self.mode = Mode(mode)
        if len(mask_char) != 1 or mask_char.isspace():
            raise ValueError("mask_char must be one non-whitespace character")
        self.mask_char = mask_char
        self.indexed = indexed
        self.seed = seed
        if shift_dates and self.mode is Mode.MASK:
            raise ValueError("mask mode cannot shift dates: a mask keeps the text's length")
        self.shift_dates = shift_dates
        self.day_first = day_first

    def redact(
        self, text: str, spans: Sequence[Span], secret: bytes | None = None
    ) -> RedactionResult:
        """``secret``: the patient's secret (``redaction.patient``): surrogates and the date
        shift then match across all of the patient's documents. ``shift_dates`` in label mode
        needs it; without one, dates become labels."""
        validate_spans_against_text(text, spans)
        groups = _merge_groups(spans)
        merged = [g[0] for g in groups]
        absorbed = sum(g[2] for g in groups)
        surrogates = None
        if self.mode is Mode.SURROGATE:
            real = [(s.label, text[s.start : s.end]) for s in spans]
            surrogates = SurrogateGenerator(
                self.seed, avoid=real, secret=secret, day_first=self.day_first
            )
        elif self.shift_dates and secret is not None:
            dates = [(s.label, text[s.start : s.end]) for s in spans if s.label is EntityType.DATE]
            surrogates = SurrogateGenerator(avoid=dates, secret=secret, day_first=self.day_first)
        index: dict[EntityType, dict[str, int]] = {}
        pieces: list[str] = []
        records: list[Replacement] = []
        pos = out_len = 0
        for s, mixed, _ in groups:
            gap = text[pos : s.start]
            pieces.append(gap)
            out_len += len(gap)
            original = text[s.start : s.end]
            new, method = self._replace(original, s.label, surrogates, index, mixed)
            pieces.append(new)
            records.append(
                Replacement(s.start, s.end, out_len, out_len + len(new), s.label, method)
            )
            out_len += len(new)
            pos = s.end
        pieces.append(text[pos:])
        return RedactionResult(
            text="".join(pieces),
            mode=self.mode,
            replacements=tuple(records),
            merged=absorbed,
            counts=dict(Counter(s.label.value for s in merged)),
        )

    def _replace(
        self,
        original: str,
        label: EntityType,
        surrogates: SurrogateGenerator | None,
        index: dict[EntityType, dict[str, int]],
        mixed: bool = False,
    ) -> tuple[str, str]:
        if self.mode is Mode.MASK:
            masked = "".join(c if c in _KEEP_IN_MASK else self.mask_char for c in original)
            return masked, "mask"
        if surrogates is not None and (self.mode is Mode.SURROGATE or label is EntityType.DATE):
            fake = None if mixed else surrogates.surrogate(label, original)
            if fake is not None and fake.casefold() != original.casefold():
                return fake, "surrogate"
            return self._label(original, label, index), "label_fallback"
        return self._label(original, label, index), "label"

    def _label(
        self, original: str, label: EntityType, index: dict[EntityType, dict[str, int]]
    ) -> str:
        if not self.indexed:
            return f"[{label.value}]"
        seen = index.setdefault(label, {})
        key = " ".join(original.casefold().split())
        number = seen.setdefault(key, len(seen) + 1)
        return f"[{label.value}_{number}]"


def redact(
    text: str,
    spans: Sequence[Span],
    mode: Mode | str = Mode.LABEL,
    **options: object,
) -> RedactionResult:
    """Convenience wrapper: ``Redactor(mode, **options).redact(text, spans)``."""
    return Redactor(mode, **options).redact(text, spans)  # type: ignore[arg-type]

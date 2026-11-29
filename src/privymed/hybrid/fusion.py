"""Hybrid detector: RoBERTa predictions refined by deterministic rules (Milestone 6).

Every rule is motivated by a dev error analysis finding (reports/analysis/dev_errors.json)
and can be switched off for ablation:

A ``name_filter``  Drop PATIENT/STAFF spans with fewer than 2 letters that stand alone (no
                   letter on either side). Dev: 129 of RoBERTa's 146 spurious predictions were
                   the "Y" in "Reply Y to confirm" (an unseen SMS template) tagged as STAFF.
                   No gold name in train (17,741) or dev has fewer than 2 letters. Revised once
                   on dev: the first version also dropped in-word fragments of real names.
B ``regex_snap``   For structured types (EMAIL, PHONE, CNIC, ID, DATE), when a same-type regex
                   span *contains* a model span, use the regex boundaries. Dev: RoBERTa had 5
                   EMAIL boundary errors (emails split at the last "."). Review M6-1: the first
                   version snapped to any overlapping regex span and could shrink or shift a
                   correct span ("1 March" -> "March 11"); only containing spans are used now.
C ``regex_add``    Add regex spans of structured types that no model span overlaps — a
                   safety net for formats the model missed (0 such misses on dev, so its
                   value must be measured on test-OOD, not assumed).

Name/role decisions (PATIENT vs STAFF) are left to the model: regex is weaker there.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from privymed.detectors.base import Detector
from privymed.detectors.regex import RegexDetector
from privymed.detectors.transformer import TransformerDetector, selected_checkpoint
from privymed.schema import EntityType, Span

if TYPE_CHECKING:
    from privymed.onnx.runtime import OnnxDetector

E = EntityType
STRUCTURED = frozenset({E.EMAIL, E.PHONE, E.CNIC, E.ID, E.DATE})
NAMES = frozenset({E.PATIENT, E.STAFF})
MIN_NAME_LETTERS = 2


NEIGHBOUR_GAP = 2  # characters; "B. Brown" -> "B" and "Brown" are 2 apart


def _implausible_standalone_name(text: str, span: Span, model: Sequence[Span]) -> bool:
    """A PATIENT/STAFF span with < 2 letters that is a standalone token (e.g. "Reply Y").

    Kept (not dropped):
    * fragments inside a word ("K" of "Kiani", pieces of "BHATTI") — dropping them leaked 9
      extra characters on dev (first version of rule A);
    * a letter with another name span within ``NEIGHBOUR_GAP`` characters, i.e. a split-off
      initial or prefix ("B" of "B. Brown", "O" of "O'Reilly") — review M6-5.
    """
    if span.label not in NAMES:
        return False
    if sum(c.isalpha() for c in text[span.start : span.end]) >= MIN_NAME_LETTERS:
        return False
    before = text[span.start - 1] if span.start > 0 else ""
    after = text[span.end] if span.end < len(text) else ""
    if before.isalpha() or after.isalpha():
        return False
    return not any(
        o is not span
        and o.label in NAMES
        and (0 <= o.start - span.end <= NEIGHBOUR_GAP or 0 <= span.start - o.end <= NEIGHBOUR_GAP)
        for o in model
    )


def _containing_regex_span(model_span: Span, regex: Sequence[Span]) -> Span | None:
    """Shortest same-type regex span that fully contains the model span, if any.

    Review M6-1: snapping to the *first overlapping* regex span could shrink or shift a
    correct span ("1 March" -> "March 11" in "1 March 11:45 PM" leaked the day). Every
    beneficial snap on train (686/687) and dev (10/10) was an expansion, so only containing
    spans are used.
    """
    containing = [
        r
        for r in regex
        if r.label is model_span.label and r.start <= model_span.start and r.end >= model_span.end
    ]
    return min(containing, key=lambda r: (r.end - r.start, r.start), default=None)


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
        if name_filter and _implausible_standalone_name(text, m, model):
            continue
        if regex_snap and m.label in STRUCTURED:
            match = _containing_regex_span(m, regex)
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


BACKENDS = ("torch", "onnx", "onnx-int8")


class HybridDetector(Detector):
    """Transformer + regex fusion. Batch-capable (the transformer dominates the cost).

    ``backend="onnx"`` runs the same checkpoint's ONNX fp32 export (Milestone 9: identical
    predictions to PyTorch, no PyTorch needed) — used by the web app (Milestone 10).
    ``backend="onnx-int8"`` runs the dynamic-int8 export one window per call — the model the
    in-browser demo uses (Milestone 11); it is batch-dependent, so batching is refused.
    """

    name = "hybrid"
    prefers_batch = True

    def __init__(
        self,
        checkpoint: str | None = None,
        name_filter: bool = True,
        regex_snap: bool = True,
        regex_add: bool = True,
        batch_size: int = 32,
        backend: str = "torch",
        threads: int | None = None,
        model: TransformerDetector | OnnxDetector | None = None,
    ) -> None:
        if backend not in BACKENDS:
            raise ValueError(f"backend must be one of {BACKENDS}, got {backend!r}")
        ckpt = checkpoint if checkpoint is not None else str(selected_checkpoint("hybrid"))
        self.backend = backend
        self.model: TransformerDetector | OnnxDetector
        if model is not None:  # a shared, already-built model detector (web app)
            self.model = model
        elif backend in ("onnx", "onnx-int8"):
            from pathlib import Path

            from privymed.onnx.runtime import OnnxDetector

            onnx_dir = Path("models/onnx") / Path(ckpt).name
            if backend == "onnx":
                self.model = OnnxDetector(onnx_dir, "fp32", threads=threads, batch_size=batch_size)
            else:
                self.model = OnnxDetector(onnx_dir, "int8", threads=threads, batch_size=1)
        else:
            self.model = TransformerDetector(ckpt, batch_size=batch_size)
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
            "backend": self.backend,
            "model": self.model.config(),
            "min_name_letters": MIN_NAME_LETTERS,
        }

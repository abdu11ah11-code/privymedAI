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

Model v1.1 (launch plan 1.4; developed on dev only, no test-set numbers):

D ``word_snap``    Expand a model span whose start or end falls inside a word (letters or
                   digits on both sides) to the whole word. The tokenizer splits words into
                   pieces ("Lahore" -> "Lah" + "ore", "ji" -> "j" + "i", "V6" -> "V" + "6") and
                   the model can label the pieces differently, which left "Rubina j" and
                   "Mayo Hospital Lah" + "ore" in the owner's note
                   (tests/fixtures/owner_test_note_2026-12-06.txt). No gold span in train
                   (44,747) or dev (6,835) starts or ends inside a word.
E ``code_filter``  Drop ID spans shaped like clinical codes: ICD-10 ("E11.9", "ICD-10 E11.9")
                   and precordial ECG leads ("V4", "V4-V6"). Not personal identifiers. Train
                   and dev contain no such codes and no gold ID of this shape (0 of 5,616 /
                   203), so dev cannot measure the rule; the owner's note motivates it.
                   Rule-cue rule (CLAUDE.md rule 3): the pattern contains the literal "ICD",
                   which occurs in neither train nor dev. It is allowed because rule 3 governs
                   cues that *detect* PII (``detectors/cues.py``, linted by tests/test_cues.py)
                   and exists to stop test-template wording fitting the detectors to the test
                   sets. This filter only *removes* spans; "ICD" is part of the code's own
                   text, not surrounding context; it came from the owner's note, not from test
                   data; and the test sets are spent (launch plan rule 2), so it cannot be
                   tuned on them. It therefore does not live in ``cues.py``.

Model v1.2 (owner's real-browser check of the public demo; dev only, no test-set numbers):

F ``punct_merge``  Merge two spans of the same type separated only by punctuation from
                   ``MERGE_PUNCT`` (". - / @"), with no whitespace: the in-browser int8 model
                   split "rubina.qureshi68@example.com" at the last "." and left the "."
                   visible. The server hybrid already joins it through rule B; the browser
                   has no regex rules. No pair of gold spans in train (44,747) or dev (6,835)
                   has the same type and only these characters between them. Runs after
                   overlap resolution and before rule E, so a merged "V4-V6" is still dropped
                   as a whole.

Name/role decisions (PATIENT vs STAFF) are left to the model: regex is weaker there.
"""

from __future__ import annotations

import re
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
# Rule G (v2 schema, PKLI P3): types whose rules are near-exact on v2 dev (E-016).
STRUCTURED_V2 = STRUCTURED | {E.GOV_ID, E.FINANCIAL, E.VEHICLE, E.WEB, E.DEVICE_ID, E.AGE}
NAMES = frozenset({E.PATIENT, E.STAFF})
MIN_NAME_LETTERS = 2


NEIGHBOUR_GAP = 2  # characters; "B. Brown" -> "B" and "Brown" are 2 apart
# Removes spans, never detects PII: not a rule cue (see rule E above; CLAUDE.md rule 3).
CLINICAL_CODE = re.compile(
    r"(?:ICD-?10:?\s*)?[A-Z][0-9]{2}(?:\.[0-9]{1,4})?"  # ICD-10: E11.9, I21.0, ICD-10 E11.9
    r"|V[1-9]R?(?:\s*-\s*V[1-9]R?)?"  # precordial ECG leads: V4, V4R, V4-V6
)


def snap_to_words(text: str, span: Span) -> Span:
    """Rule D: extend a span whose edge falls inside a word to the whole word."""
    start, end = span.start, span.end
    while start > 0 and text[start - 1].isalnum() and text[start].isalnum():
        start -= 1
    while end < len(text) and text[end - 1].isalnum() and text[end].isalnum():
        end += 1
    if (start, end) == (span.start, span.end):
        return span
    return Span(start=start, end=end, label=span.label, score=span.score, source=span.source)


MERGE_PUNCT = frozenset(".-/@")


def merge_punct_split(text: str, spans: Sequence[Span]) -> list[Span]:
    """Rule F: join same-type neighbours separated only by ``MERGE_PUNCT`` characters.

    ``spans`` must not overlap; the result is sorted by start.
    """
    out: list[Span] = []
    for s in sorted(spans, key=lambda x: x.start):
        prev = out[-1] if out else None
        gap = text[prev.end : s.start] if prev is not None else ""
        if prev is not None and prev.label is s.label and gap and set(gap) <= MERGE_PUNCT:
            out[-1] = Span(
                start=prev.start,
                end=s.end,
                label=s.label,
                score=min(prev.score, s.score),
                source="hybrid:punct_merge",
            )
        else:
            out.append(s)
    return out


def is_clinical_code(text: str, span: Span) -> bool:
    """Rule E: an ID span whose text is an ICD-10 code or an ECG lead."""
    return span.label is E.ID and CLINICAL_CODE.fullmatch(text[span.start : span.end]) is not None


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


_GROUP_SEP = re.compile(r"[ \t]*/[ \t]*")


def _split_group(text: str, span: Span) -> list[Span]:
    """Rule H (v2): "Religion/Sect: Christian / Shia" holds two GROUP values; a model span
    over both is split at the " / " (model v2.0, dev: 122 of 137 GROUP misses were such
    merged pairs, E-021)."""
    if span.label is not E.GROUP:
        return [span]
    parts, pos = [], span.start
    for m in _GROUP_SEP.finditer(text, span.start, span.end):
        if m.start() > pos:
            parts.append(span.model_copy(update={"start": pos, "end": m.start()}))
        pos = m.end()
    if pos < span.end:
        parts.append(span.model_copy(update={"start": pos, "end": span.end}))
    return parts or [span]


RELABEL_COVER = 0.8  # rule G needs the regex span to cover most of the model span


def _relabel(model_span: Span, regex: Sequence[Span]) -> Span:
    """Rule G: a differently labelled v2-structured regex span over a model span wins, if it
    covers at least ``RELABEL_COVER`` of the model span and does not turn a redacted type into
    one that is off by default (review P3-2: "4F" in "Flat 4F, Gulberg III" must not turn an
    ADDRESS into an AGE)."""
    from privymed.schema import OFF_BY_DEFAULT

    for r in regex:
        if r.label not in STRUCTURED_V2 or r.label is model_span.label:
            continue
        overlap = min(r.end, model_span.end) - max(r.start, model_span.start)
        if overlap < RELABEL_COVER * (model_span.end - model_span.start):
            continue
        if r.label in OFF_BY_DEFAULT and model_span.label not in OFF_BY_DEFAULT:
            continue
        return r.model_copy(update={"score": model_span.score, "source": "hybrid:relabel"})
    return model_span


def fuse(
    text: str,
    model: Sequence[Span],
    regex: Sequence[Span],
    name_filter: bool = True,
    regex_snap: bool = True,
    regex_add: bool = True,
    word_snap: bool = True,
    code_filter: bool = True,
    punct_merge: bool = True,
    v2: bool = False,
) -> list[Span]:
    """Combine model and regex spans for one document (pure function, easy to test).

    Rules D and E (model v1.1) and F (model v1.2) default on; v1.0 (Milestone 8) is
    ``word_snap=False, code_filter=False, punct_merge=False``.

    ``v2`` (PKLI P3, 19-type schema; ``regex`` should come from ``regex_v2``): rules B and C
    cover ``STRUCTURED_V2``, and rule G relabels: a model span overlapped by a regex span of a
    ``STRUCTURED_V2`` type with a *different* label is replaced by the regex span (E-017: the
    model calls NICOP and B-form numbers CNIC, and IBANs and passports other types; the cue
    rules are near-exact there on dev, E-016).
    """
    structured = STRUCTURED_V2 if v2 else STRUCTURED
    if word_snap:
        model = [snap_to_words(text, m) for m in model]
    if v2:
        model = [_relabel(m, regex) for m in model]
        model = [part for m in model for part in _split_group(text, m)]
    out: list[Span] = []
    for m in model:
        if name_filter and _implausible_standalone_name(text, m, model):
            continue
        if regex_snap and m.label in structured:
            match = _containing_regex_span(m, regex)
            if match is not None:
                out.append(
                    match.model_copy(update={"score": m.score, "source": "hybrid:regex_snap"})
                )
                continue
        out.append(m.model_copy(update={"source": "hybrid:model"}))
    if regex_add:
        for r in regex:
            if r.label in structured and not any(r.overlaps(o) for o in out):
                out.append(r.model_copy(update={"source": "hybrid:regex_add"}))
    # Snapping can make two model spans collapse onto one regex span: keep each range once,
    # and resolve any remaining overlap in favour of the longer span.
    out.sort(key=lambda s: (-(s.end - s.start), s.start))
    kept: list[Span] = []
    for s in out:
        if not any(s.overlaps(k) for k in kept):
            kept.append(s)
    if punct_merge:
        kept = merge_punct_split(text, kept)
    if code_filter:
        kept = [s for s in kept if not is_clinical_code(text, s)]
    return sorted(kept, key=lambda s: s.start)


BACKENDS = ("torch", "onnx", "onnx-int8", "onnx-web")


class HybridDetector(Detector):
    """Transformer + regex fusion. Batch-capable (the transformer dominates the cost).

    ``backend="onnx"`` runs the same checkpoint's ONNX fp32 export (Milestone 9: identical
    predictions to PyTorch, no PyTorch needed) — used by the web app (Milestone 10).
    ``backend="onnx-int8"`` runs the dynamic-int8 export one window per call — the model the
    in-browser demo used up to model v1.2; it is batch-dependent, so batching is refused.
    ``backend="onnx-web"`` runs ``model.web.onnx``: v2.0 with int8 stored weights and fp32
    arithmetic (``privymed.onnx.web``), the model the in-browser demo uses now.
    """

    name = "hybrid"
    prefers_batch = True

    def __init__(
        self,
        checkpoint: str | None = None,
        name_filter: bool = True,
        regex_snap: bool = True,
        regex_add: bool = True,
        word_snap: bool = True,
        code_filter: bool = True,
        punct_merge: bool = True,
        batch_size: int = 32,
        backend: str = "torch",
        threads: int | None = None,
        model: TransformerDetector | OnnxDetector | None = None,
        v2: bool = False,
    ) -> None:
        if backend not in BACKENDS:
            raise ValueError(f"backend must be one of {BACKENDS}, got {backend!r}")
        ckpt = checkpoint if checkpoint is not None else str(selected_checkpoint("hybrid"))
        self.backend = backend
        self.model: TransformerDetector | OnnxDetector
        if model is not None:  # a shared, already-built model detector (web app)
            self.model = model
        elif backend != "torch":
            from pathlib import Path

            from privymed.onnx.runtime import OnnxDetector

            onnx_dir = Path("models/onnx") / Path(ckpt).name
            if backend != "onnx-int8":
                variant = "web" if backend == "onnx-web" else "fp32"
                self.model = OnnxDetector(onnx_dir, variant, threads=threads, batch_size=batch_size)
            else:
                self.model = OnnxDetector(onnx_dir, "int8", threads=threads, batch_size=1)
        else:
            self.model = TransformerDetector(ckpt, batch_size=batch_size)
        self.batch_size = batch_size
        if v2:  # PKLI P3: 19-type rules (regex_v2) and rule G
            from privymed.detectors.regex_v2 import RegexV2Detector

            self.regex: RegexDetector = RegexV2Detector()
        else:
            self.regex = RegexDetector()
        self.rules = {
            "name_filter": name_filter,
            "regex_snap": regex_snap,
            "regex_add": regex_add,
            "word_snap": word_snap,
            "code_filter": code_filter,
            "punct_merge": punct_merge,
        }
        if v2:  # only then, so v1 configs and reports keep their exact shape
            self.rules["v2"] = True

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

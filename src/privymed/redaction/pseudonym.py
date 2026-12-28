"""Keyed, consistent pseudonyms (PKLI plan, Phase 1).

``[PATIENT_7f3a9c1e04b2d861]``: the label plus the first 16 hex digits (64 bits) of
HMAC-SHA256(key, label + normalised value). The same value (case and spacing ignored) gets
the same code in every row, file and job that uses the same key; without the key the codes
cannot be recomputed from a guessed value. Different labels never share a code.

The key comes from ``PRIVYMED_PSEUDONYM_KEY`` or a key file, is at least 16 bytes, and is
never written to outputs, reports or logs. Losing it means new codes for the next job;
sharing it lets the holder test guesses ("is Amina Khan PATIENT_7f3a9c1e04b2d861?"), so keep it
like a password. Pseudonymised text is still personal data in most laws: this is
de-identification, not anonymisation.
"""

from __future__ import annotations

import hashlib
import hmac
import os
from collections.abc import Sequence
from pathlib import Path

from privymed.redaction.engine import Mode, RedactionResult, Redactor
from privymed.schema import EntityType, Span

KEY_ENV = "PRIVYMED_PSEUDONYM_KEY"
MIN_KEY_BYTES = 16
CODE_HEX = 16  # 64 bits: ~3e-8 chance of any collision among 1 million distinct values


def load_key(key_file: str | None = None) -> bytes:
    """The key from ``key_file`` if given, else from ``PRIVYMED_PSEUDONYM_KEY``, stripped.

    Exits with a message (never the key) when it is shorter than ``MIN_KEY_BYTES``.
    """
    if key_file:
        key = Path(key_file).read_bytes().strip()
    else:
        key = os.environ.get(KEY_ENV, "").strip().encode("utf-8")
    if len(key) < MIN_KEY_BYTES:
        raise SystemExit(
            f"pseudonym mode needs a key of at least {MIN_KEY_BYTES} bytes: set {KEY_ENV} "
            "or pass --key-file"
        )
    return key


def code(key: bytes, label: EntityType, value: str) -> str:
    """``[LABEL_<16 hex>]`` for a value; case and runs of whitespace do not change it."""
    normalised = " ".join(value.casefold().split())
    digest = hmac.new(key, f"{label.value}\x1f{normalised}".encode(), hashlib.sha256)
    return f"[{label.value}_{digest.hexdigest()[:CODE_HEX]}]"


def pseudonymise(text: str, spans: Sequence[Span], key: bytes) -> tuple[str, dict[str, int]]:
    """Replace each (merged) span with its keyed code; returns (text, counts per label)."""
    result = Redactor(Mode.LABEL).redact(text, spans)  # merges overlaps like every mode
    return apply_codes(text, result, key), dict(result.counts)


def apply_codes(text: str, result: RedactionResult, key: bytes) -> str:
    """Codes in place of the labels of a label-mode result; shifted dates stay."""
    pieces, pos = [], 0
    for r in result.replacements:
        pieces.append(text[pos : r.start])
        pieces.append(
            result.text[r.new_start : r.new_end]
            if r.method == "surrogate"
            else code(key, r.label, text[r.start : r.end])
        )
        pos = r.end
    pieces.append(text[pos:])
    return "".join(pieces)

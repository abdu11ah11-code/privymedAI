"""Redaction: turn detected spans into masked, labelled or surrogate text (Milestone 7)."""

from privymed.redaction.engine import (
    MASK_CHAR,
    Mode,
    RedactionResult,
    Redactor,
    Replacement,
    merge_spans,
    redact,
)
from privymed.redaction.surrogates import SurrogateGenerator

__all__ = [
    "MASK_CHAR",
    "Mode",
    "RedactionResult",
    "Redactor",
    "Replacement",
    "SurrogateGenerator",
    "merge_spans",
    "redact",
]

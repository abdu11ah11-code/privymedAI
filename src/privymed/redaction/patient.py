"""One secret per patient, so a patient's notes stay consistent (launch plan 3.4).

``patient_secret(key, number)`` = HMAC-SHA256(job key, purpose + normalised patient number).
The surrogate generator draws the date shift and every fake value from it. Nothing is stored:
the same key and patient number give the same values in every row, worker, file and job, and
without the key neither can be recomputed from a guessed patient number.

The patient number is compared without case and extra spaces. "MRN-0042" and "MRN 42" are
different patients here: clean the column first.
"""

from __future__ import annotations

import hashlib
import hmac
from typing import Any

_PURPOSE = "privymed-patient-surrogates-v1"


def patient_number(value: Any) -> str:
    """The patient number as text ("" if there is none). Excel may store 42 as 42.0."""
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return " ".join(str(value).casefold().split())


def patient_secret(key: bytes, number: str) -> bytes | None:
    """``None`` for a blank number: such a record must not share values with any other."""
    if not number:
        return None
    return hmac.new(key, f"{_PURPOSE}\x1f{number}".encode(), hashlib.sha256).digest()

"""Surrogate values for redaction (Milestone 7).

A surrogate replaces a detected entity with a realistic *fake* value of the same type, so
the redacted note still reads naturally. Design choices:

* **Consistent within one call.** The same entity gets the same surrogate everywhere in a
  document ("Ayesha Khan" ... "Khan" -> "Sana Malik" ... "Malik"): names are mapped token by
  token, numbers digit-string by digit-string. Across calls the mapping is fresh, so two
  redacted documents cannot be linked through their surrogates.
* **Unpredictable by default.** The seed comes from ``secrets`` unless one is given (tests,
  reproducible demos). A seed derived from the text would let anyone who can guess the
  original confirm the guess by re-running the redaction.
* **Format-preserving for structured types.** PHONE / CNIC / ID / EMAIL keep their layout
  (separators, length, letter case); only identifying characters change.
* **Date shifting.** All dates in a call move by the same random offset (30-365 days either
  way), so intervals and ages stay correct. A date that cannot be parsed returns ``None`` and
  the engine falls back to a ``[DATE]`` label — never to the original.
* **Never the original.** A surrogate equal to the original value is redrawn.

The original values are kept only in memory in this object's caches and are never logged.
"""

from __future__ import annotations

import calendar
import datetime as dt
import re
import secrets
import string
import threading
from collections import Counter
from collections.abc import Callable, Iterable
from random import Random

from privymed.data_generation.entities import EntityFactory
from privymed.schema import EntityType

E = EntityType

# Record-type prefixes kept in ID surrogates: they say what kind of number it is, not whose.
GENERIC_ID_PREFIXES = frozenset({"MRN", "MR", "PT", "IP", "OPD", "LAB", "ADM", "REG", "ID"})
# Domain endings and free-mail providers kept in EMAIL surrogates (they identify no one;
# an organisation's own domain is scrambled).
GENERIC_DOMAIN_PARTS = frozenset({"com", "org", "net", "edu", "gov", "co", "pk", "uk", "au", "ca"})
FREEMAIL = frozenset({"gmail", "yahoo", "hotmail", "outlook", "live", "icloud", "proton"})

MONTHS = tuple(calendar.month_name)[1:]
_MONTH_INDEX = {m.lower(): i + 1 for i, m in enumerate(MONTHS)} | {
    m[:3].lower(): i + 1 for i, m in enumerate(MONTHS)
}
_MONTH_INDEX["sept"] = 9
_NUMERIC_DATE = re.compile(r"(\d{1,2})([/.\-])(\d{1,2})\2(\d{4}|\d{2})")
_ISO_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_DATE_PART = re.compile(
    r"(?P<day>\d{1,2})(?P<suf>st|nd|rd|th)?(?!\d)|(?P<year>\d{4})|(?P<month>[A-Za-z]+)"
)
_NAME_TOKEN = re.compile(r"[^\W\d_]+")
_REF_LEAP_YEAR = 2000  # used when a date has no year, so 29 February stays valid
_WORD = re.compile(r"[^\W\d_]{3,}")
_local = threading.local()


def _shared_factory(seed: int) -> EntityFactory:
    """One EntityFactory per thread, reseeded per call (building Faker locales is slow)."""
    factory: EntityFactory | None = getattr(_local, "factory", None)
    if factory is None:
        factory = _local.factory = EntityFactory(seed=seed)
    else:
        factory.reseed(seed)
    return factory


class SurrogateGenerator:
    """Produces consistent fake values for one redaction call (one document)."""

    def __init__(
        self,
        seed: int | None = None,
        max_shift_days: int = 365,
        avoid: Iterable[tuple[EntityType, str]] = (),
    ) -> None:
        """``avoid``: the document's real (label, value) pairs. No surrogate may equal one of
        them, and no surrogate may contain a word of a real name (shared surnames would
        otherwise re-create a real person's name elsewhere in the note)."""
        seed = secrets.randbits(32) if seed is None else seed
        self.rng = Random(seed)
        self.factory = _shared_factory(self.rng.randrange(2**32))
        avoid = list(avoid)
        self._avoid_values = {_norm(v) for _, v in avoid}
        self._avoid_words = {
            w.casefold()
            for lab, v in avoid
            if lab in (E.PATIENT, E.STAFF)
            for w in _WORD.findall(v)
        }
        if max_shift_days < 30:
            raise ValueError("max_shift_days must be >= 30")
        self.date_shift = dt.timedelta(
            days=self.rng.randint(30, max_shift_days) * self.rng.choice((-1, 1))
        )
        self._values: dict[tuple[EntityType, str], str] = {}
        self._name_tokens: dict[str, str] = {}
        self._initials: dict[str, str] = {}
        self._digit_runs: dict[str, str] = {}
        self.fallbacks: Counter[str] = Counter()

    # ------------------------------------------------------------------ public
    def surrogate(self, label: EntityType, original: str) -> str | None:
        """Fake value for ``original``; ``None`` if no safe surrogate can be built."""
        if label in (E.PATIENT, E.STAFF):
            return self._name(original)
        if label is E.DATE:
            out = self._date(original)
            if out is None:
                self.fallbacks["DATE"] += 1
            return out
        if label in (E.PHONE, E.CNIC):
            keep = _phone_prefix_len(original) if label is E.PHONE else 0
            out = self._numeric(original, keep)
            if out is None:
                self.fallbacks[label.value] += 1
            return out
        if label is E.ID:
            out = self._record_id(original)
            if out is None:
                self.fallbacks["ID"] += 1
            return out
        if label is E.EMAIL:
            return self._email(original)
        key = (label, _norm(original))
        if key not in self._values:
            make = self.factory.hospital if label is E.HOSPITAL else self.factory.address
            self._values[key] = self._redraw(original, lambda: make().text, self._allowed)
        return self._values[key]

    # ------------------------------------------------------------------ names
    def _name(self, original: str) -> str:
        tokens = list(_NAME_TOKEN.finditer(original))
        surname_first = "," in original  # "Khan, Ayesha"
        pieces, pos = [], 0
        for i, m in enumerate(tokens):
            pieces.append(original[pos : m.start()])
            is_given = (i == 1) if surname_first else (i == 0 and len(tokens) > 1)
            pieces.append(_match_case(m.group(), self._name_token(m.group(), is_given)))
            pos = m.end()
        pieces.append(original[pos:])
        return "".join(pieces)

    def _name_token(self, token: str, is_given: bool) -> str:
        key = token.casefold()
        if len(token) == 1:  # an initial
            if key not in self._initials:
                letters = [c for c in string.ascii_uppercase if c.casefold() != key]
                self._initials[key] = self.rng.choice(letters)
            return self._initials[key]
        if key not in self._name_tokens:
            used = set(self._name_tokens.values())
            for _ in range(100):
                person = self.factory.person()
                cand = person.first if is_given else person.last
                cand = cand.split()[0]
                ok = cand.casefold() not in self._avoid_words or len(cand) < 3
                if cand.casefold() != key and cand not in used and ok:
                    break
            self._name_tokens[key] = cand
        return self._name_tokens[key]

    # ------------------------------------------------------------------ numbers
    def _digits_for(self, digits: str) -> str:
        """Consistent random digit string of the same length (never the same digits)."""
        if digits not in self._digit_runs:
            self._digit_runs[digits] = self._redraw(
                digits, lambda: "".join(self.rng.choice(string.digits) for _ in digits)
            )
        return self._digit_runs[digits]

    def _numeric(self, original: str, keep: int = 0) -> str | None:
        """Digits replaced in place; ``None`` if there are no digits to replace."""
        digits = "".join(c for c in original if c.isdigit())
        if not digits:
            return None  # nothing format-preserving to change: the engine uses a label
        if len(digits) <= keep:
            keep = 0
        fresh = iter(digits[:keep] + self._digits_for(digits[keep:]))
        return "".join(next(fresh) if c.isdigit() else c for c in original)

    def _record_id(self, original: str) -> str | None:
        key = (E.ID, original)
        if key not in self._values:
            numeric = self._numeric(original)
            if numeric is None:
                return None
            out = []
            for run in re.finditer(r"[A-Za-z]+|[^A-Za-z]+", numeric):
                text = run.group()
                if text.isalpha() and text.upper() not in GENERIC_ID_PREFIXES:
                    text = _match_case(text, self._random_letters(len(text)))
                out.append(text)
            self._values[key] = "".join(out)
        return self._values[key]

    def _email(self, original: str) -> str:
        key = (E.EMAIL, original.casefold())
        if key not in self._values:
            local, at, domain = original.rpartition("@")
            if not at:
                local, domain = original, ""
            parts = domain.split(".") if domain else []
            keep_from = len(parts)
            while keep_from > 1 and parts[keep_from - 1].lower() in GENERIC_DOMAIN_PARTS:
                keep_from -= 1
            if parts[:keep_from] and all(p.lower() in FREEMAIL for p in parts[:keep_from]):
                keep_from = 0
            new_parts = [self._scramble(p) for p in parts[:keep_from]] + parts[keep_from:]
            self._values[key] = self._email_local(local) + at + ".".join(new_parts)
        return self._values[key]

    def _email_local(self, local: str) -> str:
        """Name parts already replaced in this document reuse their surrogate
        ("ayesha.khan" -> "kimberly.hill" when Ayesha Khan -> Kimberly Hill); the rest is
        scrambled. A fully kept local part is scrambled anyway."""
        out: list[str] = []
        pos = 0
        for m in re.finditer(r"[A-Za-z]+", local):
            out.append(self._scramble(local[pos : m.start()]))
            word = m.group()
            known = self._name_tokens.get(word.casefold())
            if known is not None:
                out.append(_match_case(word, _ascii(known).lower()))
            else:
                out.append(self._scramble(word))
            pos = m.end()
        out.append(self._scramble(local[pos:]))
        new = "".join(out)
        return new if new.casefold() != local.casefold() else self._scramble(local)

    def _scramble(self, text: str) -> str:
        """Random letters/digits in place of each letter/digit; punctuation kept."""
        if not any(c.isalnum() for c in text):
            return text
        return self._redraw(
            text,
            lambda: "".join(
                _match_case(c, self.rng.choice(string.ascii_lowercase))
                if c.isalpha()
                else self.rng.choice(string.digits)
                if c.isdigit()
                else c
                for c in text
            ),
        )

    def _random_letters(self, n: int) -> str:
        return "".join(self.rng.choice(string.ascii_uppercase) for _ in range(n))

    # ------------------------------------------------------------------ dates
    def _date(self, original: str) -> str | None:
        if m := _ISO_DATE.fullmatch(original):
            d = _safe_date(int(m[1]), int(m[2]), int(m[3]))
            return None if d is None else (d + self.date_shift).isoformat()
        if m := _NUMERIC_DATE.fullmatch(original):
            return self._numeric_date(m)
        return self._textual_date(original)

    def _numeric_date(self, m: re.Match[str]) -> str | None:
        a, sep, b, y = m[1], m[2], m[3], m[4]
        day_first = not (int(a) <= 12 < int(b))  # day-first (PK convention) unless impossible
        day, month = (a, b) if day_first else (b, a)
        year = int(y) + (2000 if int(y) < 50 else 1900) if len(y) == 2 else int(y)
        d = _safe_date(year, int(month), int(day))
        if d is None:
            return None
        s = d + self.date_shift
        new_day, new_month = _pad(s.day, day), _pad(s.month, month)
        new_year = f"{s.year % 100:02d}" if len(y) == 2 else str(s.year)
        first, second = (new_day, new_month) if day_first else (new_month, new_day)
        return f"{first}{sep}{second}{sep}{new_year}"

    def _textual_date(self, original: str) -> str | None:
        day = month = year = None
        slots: dict[str, re.Match[str]] = {}
        for m in _DATE_PART.finditer(original):
            kind = m.lastgroup if m.lastgroup != "suf" else "day"
            if kind == "month":
                if m.group().lower() not in _MONTH_INDEX:
                    return None  # an unknown word: not a date we understand
                kind_value = _MONTH_INDEX[m.group().lower()]
                if month is not None:
                    return None
                month, slots["month"] = kind_value, m
            elif m.group("year"):
                if year is not None:
                    return None
                year, slots["year"] = int(m.group()), m
            else:
                if day is not None:
                    return None
                day, slots["day"] = int(m.group("day")), m
        if month is None or (day is None and year is None):
            return None
        d = _safe_date(year or _REF_LEAP_YEAR, month, day or 15)
        if d is None:
            return None
        s = d + self.date_shift
        out, pos = [], 0
        for name in sorted(slots, key=lambda k: slots[k].start()):
            m = slots[name]
            out.append(original[pos : m.start()])
            if name == "month":
                word = MONTHS[s.month - 1]
                orig = m.group().lower()
                if (len(orig) == 3 and orig != "may") or orig == "sept":
                    word = word[:3]  # abbreviated in, abbreviated out
                out.append(_match_case(m.group(), word))
            elif name == "year":
                out.append(str(s.year))
            else:
                text = _pad(s.day, m.group("day"))
                out.append(text + (_ordinal(s.day) if m.group("suf") else ""))
            pos = m.end()
        out.append(original[pos:])
        return "".join(out)

    # ------------------------------------------------------------------ helpers
    def _allowed(self, cand: str) -> bool:
        """Not a real value of this document and no real name word inside it."""
        if _norm(cand) in self._avoid_values:
            return False
        return not any(w.casefold() in self._avoid_words for w in _WORD.findall(cand))

    def _redraw(
        self, original: str, make: Callable[[], str], ok: Callable[[str], bool] | None = None
    ) -> str:
        for _ in range(100):
            cand = str(make())
            if cand.casefold() != original.casefold() and (ok is None or ok(cand)):
                return cand
        raise RuntimeError("could not draw a surrogate different from the original")


def _norm(text: str) -> str:
    return " ".join(text.casefold().split())


def _ascii(text: str) -> str:
    import unicodedata

    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z]", "", folded) or "x"


def _phone_prefix_len(original: str) -> int:
    """Digits kept in a phone surrogate: a ``+``-country code, or a leading trunk ``0``."""
    s = original.lstrip("(")
    if s.startswith("+"):
        m = re.match(r"\+(\d{1,3})", s)
        return len(m.group(1)) if m else 0
    return 1 if s.startswith("0") else 0


def _match_case(template: str, value: str) -> str:
    if template.isupper() and len(template) > 1:
        return value.upper()
    if template.islower():
        return value.lower()
    if template[:1].isupper():
        return value[:1].upper() + value[1:]
    return value


def _pad(n: int, like: str) -> str:
    return f"{n:02d}" if len(like) == 2 else str(n)


def _ordinal(day: int) -> str:
    if 11 <= day % 100 <= 13:
        return "th"
    return {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")


def _safe_date(year: int, month: int, day: int) -> dt.date | None:
    try:
        return dt.date(year, month, day)
    except ValueError:
        return None

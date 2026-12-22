"""Surrogate values for redaction (Milestone 7).

A surrogate replaces a detected entity with a realistic *fake* value of the same type, so
the redacted note still reads naturally. Design choices:

* **Consistent within one call.** The same entity gets the same surrogate everywhere in a
  document ("Ayesha Khan" ... "Khan" -> "Sana Malik" ... "Malik"): names are mapped token by
  token, numbers digit-string by digit-string. Across calls the mapping is fresh, so two
  redacted documents cannot be linked through their surrogates.
* **Optionally consistent per patient** (``secret``, launch plan 3.4). Every draw is then
  seeded with HMAC-SHA256(secret, kind + value), so all notes of one patient share one date
  shift and one fake value per real value, in any order and on any worker, without keeping a
  table of real values. The secret is derived from the job key and the patient number
  (``redaction.patient``), so it differs between patients and cannot be recomputed without the
  key. Two safety rules still win over consistency in a rare note: a fake value that would
  repeat a real word of that note (city names excepted), or another fake name in it, is drawn
  again.
* **Unpredictable by default.** Without an explicit seed, the generator is seeded with 256
  bits from ``secrets`` and the date shift is drawn from the OS generator separately, so
  neither can be recovered by enumerating seeds (review M7-I1: a 32-bit Mersenne Twister
  seed could be brute-forced from one published phone surrogate, revealing the shift). A
  seed derived from the text would be worse still: anyone who can guess the original could
  confirm the guess by re-running the redaction. Explicit seeds are for tests and demos.
* **Format-preserving for structured types.** PHONE / CNIC / ID / EMAIL and the v2 number
  types (GOV_ID, FINANCIAL, VEHICLE, DEVICE_ID) keep their layout (separators, length, letter
  case); only identifying characters change. LOCATION becomes another city; the other v2 types
  (AGE, WEB, OCCUPATION, EMPLOYER, GROUP) become a label.
* **Date shifting.** All dates in a call move by the same random offset (30-365 days either
  way), so intervals and ages stay correct. Numeric day/month order is decided once per
  document when the document's dates allow it.
* **Refuse rather than leak.** ``surrogate`` returns ``None`` (the engine then uses a label)
  when a value cannot be handled safely: an unparseable date, a "name" containing digits, a
  phone containing letters, or no acceptable draw. It never returns the original.
* **No real values.** ``avoid`` lists the document's real values. Except for dates (the shift
  must stay constant, so a shifted date may coincide with another real date — this reveals
  nothing beyond the shift itself), no surrogate equals a real value, and no surrogate
  contains a distinctive word of a real name, hospital or address (shared surnames and
  shared localities would otherwise re-create real values).

Original values are held only in this object's in-memory caches and are never logged.
"""

from __future__ import annotations

import calendar
import datetime as dt
import hashlib
import hmac
import re
import secrets
import string
import threading
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterable
from random import Random

from privymed.data_generation import pools
from privymed.data_generation.entities import EntityFactory
from privymed.schema import EntityType

E = EntityType

# Record-type prefixes kept in ID surrogates: they say what kind of number it is, not whose.
GENERIC_ID_PREFIXES = frozenset({"MRN", "MR", "PT", "IP", "OPD", "LAB", "ADM", "REG", "ID"})
# Domain endings and free-mail providers kept in EMAIL surrogates (they identify no one;
# an organisation's own domain is scrambled).
GENERIC_DOMAIN_PARTS = frozenset({"com", "org", "net", "edu", "gov", "co", "pk", "uk", "au", "ca"})
FREEMAIL = frozenset({"gmail", "yahoo", "hotmail", "outlook", "live", "icloud", "proton"})
# Titles and degrees inside a name span are kept as they are and never count as name words.
TITLES = frozenset(
    {"dr", "prof", "mr", "mrs", "ms", "miss", "mx", "sir", "madam", "sister", "nurse",
     "md", "mbbs", "fcps", "frcs", "mrcp", "phd"}
)  # fmt: skip
# Words of hospitals / addresses that identify nothing on their own.
GENERIC_PLACE_WORDS = frozenset(
    {w.casefold() for s in pools.HOSPITAL_SUFFIXES for w in re.findall(r"[^\W\d_]+", s)}
    | {"house", "street", "road", "lane", "flat", "plot", "block", "heights", "mohallah",
       "town", "phase", "colony", "sector", "suite", "apt", "apartment", "unit", "floor",
       "city", "pakistan", "the", "and", "near"}
)  # fmt: skip
# Numbers with letters: surrogates keep the layout, like a record number (v2 types).
CODE_LABELS = frozenset({E.ID, E.GOV_ID, E.FINANCIAL, E.VEHICLE, E.DEVICE_ID})
# v2 types with no realistic surrogate that is also safe: they become a label.
LABEL_ONLY = frozenset({E.AGE, E.WEB, E.OCCUPATION, E.EMPLOYER, E.GROUP})
PHONE_LETTERS = frozenset({"ext", "x"})  # letters allowed inside a PHONE span

MONTHS = tuple(calendar.month_name)[1:]
_MONTH_INDEX = {m.lower(): i + 1 for i, m in enumerate(MONTHS)} | {
    m[:3].lower(): i + 1 for i, m in enumerate(MONTHS)
}
_MONTH_INDEX["sept"] = 9
_NUMERIC_DATE = re.compile(r"(\d{1,2})([/.\-])(\d{1,2})\2(\d{4}|\d{2})")
_ISO_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})([T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)?")
_DATE_PART = re.compile(
    r"(?<!\d)(?:(?P<year>\d{4})|(?P<day>\d{1,2})(?P<suf>(?i:st|nd|rd|th))?)(?!\d)"
    r"|(?P<month>[A-Za-z]+)"
)
# A letter followed by letters or combining marks ("Zoë" is one token: review M7-M3).
_NAME_TOKEN = re.compile(r"[^\W\d_](?:[^\W\d_]|[̀-ͯ])*")
_WORD = re.compile(r"[^\W\d_]{3,}")
_REF_LEAP_YEAR = 2000  # used when a date has no year, so 29 February stays valid
_FIRST_NAMES = frozenset(
    n.casefold()
    for names in (
        pools.PK_MALE_FIRST,
        pools.PK_FEMALE_FIRST,
        pools.AMBIG_FIRST_F,
        pools.AMBIG_FIRST_M,
    )
    for n in names
)
_CITIES = frozenset(city.casefold() for city, *_ in pools.PK_CITIES)
_CITY_WORDS = frozenset(w for city in _CITIES for w in _WORD.findall(city))
_local = threading.local()


def _thread_factory() -> EntityFactory:
    """One EntityFactory per thread (building its Faker locales is slow). Every use is
    preceded by a reseed from the owning generator's RNG, so results do not depend on other
    generators used in the same thread (review M7-M2)."""
    factory: EntityFactory | None = getattr(_local, "factory", None)
    if factory is None:
        factory = _local.factory = EntityFactory(seed=0)
    return factory


class SurrogateGenerator:
    """Produces consistent fake values for one redaction call (one document)."""

    def __init__(
        self,
        seed: int | None = None,
        max_shift_days: int = 365,
        avoid: Iterable[tuple[EntityType, str]] = (),
        *,
        secret: bytes | None = None,
        day_first: bool | None = None,
    ) -> None:
        """``avoid``: the document's real (label, value) pairs (see module docstring).

        ``secret``: per-patient secret for values that stay the same across documents.
        ``day_first``: the order of every numeric date; a date that does not fit it is refused.
        ``None`` decides per document."""
        if max_shift_days < 30:
            raise ValueError("max_shift_days must be >= 30")
        self._secret = secret
        self._attempt = 0
        if secret is not None:
            self.rng = self._keyed("shift", "")
            shift = self.rng.randint(30, max_shift_days) * self.rng.choice((-1, 1))
        elif seed is None:
            self.rng = Random(secrets.randbits(256))
            sysrand = secrets.SystemRandom()
            shift = sysrand.randint(30, max_shift_days) * sysrand.choice((-1, 1))
        else:
            self.rng = Random(seed)
            shift = self.rng.randint(30, max_shift_days) * self.rng.choice((-1, 1))
        self.date_shift = dt.timedelta(days=shift)
        avoid = list(avoid)
        self._avoid_values = {_norm(v) for lab, v in avoid if lab is not E.DATE}
        self._avoid_words = {
            w.casefold()
            for lab, v in avoid
            for w in _WORD.findall(v)
            if (lab in (E.PATIENT, E.STAFF) and w.casefold() not in TITLES)
            or (
                lab in (E.HOSPITAL, E.ADDRESS, E.LOCATION)
                and w.casefold() not in GENERIC_PLACE_WORDS
            )
        }
        if secret is not None:
            # City names identify nobody, and notes name many: avoiding them would make a fake
            # address depend on which cities the note happens to mention.
            self._avoid_words -= _CITY_WORDS
            self._avoid_values -= _CITIES
        self._real_initials = {
            m.group().casefold()
            for lab, v in avoid
            if lab in (E.PATIENT, E.STAFF)
            for m in _NAME_TOKEN.finditer(v)
            if len(m.group()) == 1
        }
        self._strict_order = day_first is not None
        self._day_first = (
            day_first
            if day_first is not None
            else _document_day_first(v for lab, v in avoid if lab is E.DATE)
        )
        self._values: dict[tuple[EntityType, str], str] = {}
        self._name_tokens: dict[str, str] = {}
        self._initials: dict[str, str] = {}
        self._digit_runs: dict[str, str] = {}
        self._domain_parts: dict[str, str] = {}
        self.fallbacks: Counter[str] = Counter()

    # ------------------------------------------------------------------ keyed draws
    def _keyed(self, kind: str, value: str) -> Random:
        assert self._secret is not None
        message = f"{kind}\x1f{self._attempt}\x1f{value}".encode("utf-8", "surrogatepass")
        return Random(int.from_bytes(hmac.new(self._secret, message, hashlib.sha256).digest()))

    def _start(self, kind: str, value: str) -> None:
        """Called before the draws for one value. With a secret they depend only on the
        value, never on what else the document holds."""
        if self._secret is not None:
            self.rng = self._keyed(kind, value)

    # ------------------------------------------------------------------ public
    def surrogate(self, label: EntityType, original: str) -> str | None:
        """Fake value for ``original``; ``None`` if no safe surrogate can be built."""
        out = self._surrogate(label, original)
        if out is not None and out.casefold() == original.casefold():
            out = None
        if out is None:
            self.fallbacks[label.value] += 1
        return out

    def _surrogate(self, label: EntityType, original: str) -> str | None:
        if label in (E.PATIENT, E.STAFF):
            if any(c.isdigit() for c in original) or "@" in original:
                return None  # not a name: over-extended span or mixed content
            return self._name(original)
        if label is E.DATE:
            return self._date(original)
        if label in (E.PHONE, E.CNIC):
            words = {w.casefold() for w in re.findall(r"[A-Za-z]+", original)}
            if words and (label is E.CNIC or not words <= PHONE_LETTERS):
                return None
            keep = _phone_prefix_len(original) if label is E.PHONE else 0
            return self._checked(lambda: self._numeric(original, keep), original)
        if label in LABEL_ONLY:
            return None
        if label in CODE_LABELS:
            return self._checked(lambda: self._record_id(original), original)
        if label is E.EMAIL:
            if original.count("@") != 1:
                return None
            return self._checked(lambda: self._email(original), original)
        key = (label, _norm(original))
        if key not in self._values:
            make = {
                E.HOSPITAL: self._factory_hospital,
                E.LOCATION: self._city,
            }.get(label, self._factory_address)
            self._start(label.value, key[1])
            value = self._redraw(original, make, self._allowed)
            if value is None:
                return None
            self._values[key] = value
        return self._values[key]

    def _checked(self, make: Callable[[], str | None], original: str) -> str | None:
        """Retry a cached, format-preserving surrogate until it passes ``_allowed``."""
        try:
            for self._attempt in range(20):
                out = make()
                if out is None or self._allowed(out):
                    return out
                self._forget(original)
            return None
        finally:
            self._attempt = 0

    def _forget(self, original: str) -> None:
        digits = "".join(c for c in original if c.isdigit())
        for run in [r for r in self._digit_runs if r and digits.endswith(r)]:
            del self._digit_runs[run]
        for key in [k for k in self._values if k[1] in (original, original.casefold())]:
            del self._values[key]
        self._domain_parts.clear()

    # ------------------------------------------------------------------ factory draws
    def _factory(self) -> EntityFactory:
        factory = _thread_factory()
        factory.reseed(self.rng.randrange(2**32))
        return factory

    def _factory_hospital(self) -> str:
        return self._factory().hospital().text

    def _factory_address(self) -> str:
        return self._factory().address().text

    def _city(self) -> str:
        return self.rng.choice(pools.PK_CITIES)[0]

    # ------------------------------------------------------------------ names
    def _name(self, original: str) -> str | None:
        tokens = list(_NAME_TOKEN.finditer(original))
        words = [i for i, m in enumerate(tokens) if m.group().casefold() not in TITLES]
        # "Khan, Ayesha": a comma right after the first name word, followed by another one.
        surname_first = (
            len(words) >= 2
            and original[tokens[words[0]].end() : tokens[words[1]].start()].strip() == ","
        )
        pieces, pos = [], 0
        for i, m in enumerate(tokens):
            pieces.append(original[pos : m.start()])
            word = m.group()
            if word.casefold() in TITLES:
                pieces.append(word)
            else:
                rank = words.index(i)
                is_given = (rank == 1) if surname_first else (rank == 0 and len(words) > 1)
                new = self._name_token(word, is_given)
                if new is None:
                    return None
                pieces.append(_match_case(word, new))
            pos = m.end()
        pieces.append(original[pos:])
        return "".join(pieces)

    def _name_token(self, token: str, is_given: bool) -> str | None:
        key = unicodedata.normalize("NFC", token).casefold()
        if len(key) == 1:  # an initial: distinct per real initial, never a real initial
            if key not in self._initials:
                taken = set(self._initials.values()) | {c.upper() for c in self._real_initials}
                letters = [c for c in string.ascii_uppercase if c not in taken]
                if not letters:
                    return None
                self._start("initial", key)
                self._initials[key] = self.rng.choice(letters)
            return self._initials[key]
        if key not in self._name_tokens:
            used = {v.casefold() for v in self._name_tokens.values()}
            if self._secret is not None:  # position in this note must not change the draw
                is_given = key in _FIRST_NAMES
                self._start("name", key)
            for _ in range(100):
                person = self._factory().person()
                cand = (person.first if is_given else person.last).split()[0]
                c = cand.casefold()
                if c != key and c not in used and c not in self._avoid_words:
                    self._name_tokens[key] = cand
                    break
            else:
                return None
        return self._name_tokens[key]

    # ------------------------------------------------------------------ numbers
    def _digits_for(self, digits: str) -> str | None:
        """Consistent random digit string of the same length (never the same digits)."""
        if digits not in self._digit_runs:
            self._start("digits", digits)
            new = self._redraw(
                digits, lambda: "".join(self.rng.choice(string.digits) for _ in digits)
            )
            if new is None:
                return None
            self._digit_runs[digits] = new
        return self._digit_runs[digits]

    def _numeric(self, original: str, keep: int = 0) -> str | None:
        """Digits replaced in place; ``None`` if there are no digits to replace."""
        digits = "".join(c for c in original if c.isdigit())
        if not digits:
            return None  # nothing format-preserving to change: the engine uses a label
        if len(digits) <= keep:
            keep = 0
        tail = self._digits_for(digits[keep:])
        if tail is None:
            return None
        fresh = iter(digits[:keep] + tail)
        return "".join(next(fresh) if c.isdigit() else c for c in original)

    def _record_id(self, original: str) -> str | None:
        key = (E.ID, original)
        if key not in self._values:
            numeric = self._numeric(original)
            if numeric is None:
                return None
            self._start("letters", original)
            out = []
            for run in re.finditer(r"[^\W\d_]+|[\W\d_]+", numeric):  # any script's letters
                text = run.group()
                if text.isalpha() and text.upper() not in GENERIC_ID_PREFIXES:
                    text = _match_case(text, self._random_letters(len(text)))
                out.append(text)
            self._values[key] = "".join(out)
        return self._values[key]

    def _email(self, original: str) -> str | None:
        key = (E.EMAIL, original.casefold())
        if key not in self._values:
            local, _, domain = original.partition("@")
            parts = domain.split(".") if domain else []
            keep_from = len(parts)
            while keep_from > 1 and parts[keep_from - 1].lower() in GENERIC_DOMAIN_PARTS:
                keep_from -= 1
            if parts[:keep_from] and all(p.lower() in FREEMAIL for p in parts[:keep_from]):
                keep_from = 0
            new_parts = [self._domain_part(p) for p in parts[:keep_from]] + parts[keep_from:]
            new_local = self._email_local(local)
            if new_local is None or any(p is None for p in new_parts):
                return None
            self._values[key] = new_local + "@" + ".".join(p for p in new_parts if p is not None)
        return self._values[key]

    def _domain_part(self, part: str) -> str | None:
        """Consistent per document: two addresses at one organisation share a fake domain."""
        k = part.casefold()
        if k not in self._domain_parts:
            new = self._scramble(part)
            if new is None:
                return None
            self._domain_parts[k] = new
        return self._domain_parts[k]

    def _email_local(self, local: str) -> str | None:
        """Name parts already replaced in this document reuse their surrogate
        ("ayesha.khan" -> "kimberly.hill" when Ayesha Khan -> Kimberly Hill); the rest is
        scrambled."""
        out: list[str] = []
        pos = 0
        for m in re.finditer(r"[A-Za-z]+", local):
            out.append(local[pos : m.start()])
            word = m.group()
            known = (
                self._name_token(word, False)
                if self._secret is not None
                else self._name_tokens.get(word.casefold())
            )
            new = _match_case(word, _ascii(known).lower()) if known else self._scramble(word)
            if new is None:
                return None
            out.append(new)
            pos = m.end()
        out.append(local[pos:])
        new_local = "".join(out)
        digits = "".join(c for c in new_local if c.isdigit())
        if digits:
            tail = self._digits_for(digits)
            if tail is None:
                return None
            fresh = iter(tail)
            new_local = "".join(next(fresh) if c.isdigit() else c for c in new_local)
        return new_local if new_local.casefold() != local.casefold() else self._scramble(local)

    def _scramble(self, text: str) -> str | None:
        """Random letters/digits in place of each letter/digit; punctuation kept."""
        if not any(c.isalnum() for c in text):
            return text
        self._start("scramble", text.casefold())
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
            self._allowed,
        )

    def _random_letters(self, n: int) -> str:
        return "".join(self.rng.choice(string.ascii_uppercase) for _ in range(n))

    # ------------------------------------------------------------------ dates
    def _shift(self, d: dt.date) -> dt.date | None:
        try:
            return d + self.date_shift
        except OverflowError:  # review M7-I4: year 1 / 9999 edges
            return None

    def _date(self, original: str) -> str | None:
        if m := _ISO_DATE.fullmatch(original):
            d = _safe_date(int(m[1]), int(m[2]), int(m[3]))
            s = None if d is None else self._shift(d)
            return None if s is None else f"{s.year:04d}-{s.month:02d}-{s.day:02d}{m[4] or ''}"
        if m := _NUMERIC_DATE.fullmatch(original):
            return self._numeric_date(m)
        return self._textual_date(original)

    def _numeric_date(self, m: re.Match[str]) -> str | None:
        a, sep, b, y = m[1], m[2], m[3], m[4]
        year = int(y) + (2000 if int(y) < 50 else 1900) if len(y) == 2 else int(y)
        orders = [True, False] if self._day_first is not False else [False, True]
        if self._strict_order:
            orders.pop()
        for day_first in orders:
            day, month = (a, b) if day_first else (b, a)
            d = _safe_date(year, int(month), int(day))
            if d is not None:
                break
        else:
            return None
        s = self._shift(d)
        if s is None:
            return None
        new_day, new_month = _pad(s.day, day), _pad(s.month, month)
        new_year = f"{s.year % 100:02d}" if len(y) == 2 else f"{s.year:04d}"
        first, second = (new_day, new_month) if day_first else (new_month, new_day)
        return f"{first}{sep}{second}{sep}{new_year}"

    def _textual_date(self, original: str) -> str | None:
        day = month = year = None
        slots: dict[str, re.Match[str]] = {}
        covered = list(original)
        for m in _DATE_PART.finditer(original):
            for i in range(m.start(), m.end()):
                covered[i] = " "
            if m.group("month") is not None:
                if m.group().lower() not in _MONTH_INDEX or month is not None:
                    return None  # an unknown word, or two months: not a date we understand
                month, slots["month"] = _MONTH_INDEX[m.group().lower()], m
            elif m.group("year") is not None:
                if year is not None:
                    return None
                year, slots["year"] = int(m.group()), m
            else:
                if day is not None:
                    return None
                day, slots["day"] = int(m.group("day")), m
        if any(c.isalnum() for c in covered):
            return None  # characters we did not parse would be copied: refuse (review M7-M7)
        if month is None or (day is None and year is None):
            return None
        d = _safe_date(year or _REF_LEAP_YEAR, month, day or 15)
        s = None if d is None else self._shift(d)
        if s is None:
            return None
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
                out.append(f"{s.year:04d}")
            else:
                suffix = m.group("suf")
                text = _pad(s.day, m.group("day"))
                out.append(text + (_match_case(suffix, _ordinal(s.day)) if suffix else ""))
            pos = m.end()
        out.append(original[pos:])
        return "".join(out)

    # ------------------------------------------------------------------ helpers
    def _allowed(self, cand: str) -> bool:
        """Not a real value of this document and no distinctive real word inside it."""
        if _norm(cand) in self._avoid_values:
            return False
        return not any(w.casefold() in self._avoid_words for w in _WORD.findall(cand))

    def _redraw(
        self, original: str, make: Callable[[], str], ok: Callable[[str], bool] | None = None
    ) -> str | None:
        for _ in range(100):
            cand = str(make())
            if cand.casefold() != original.casefold() and (ok is None or ok(cand)):
                return cand
        return None  # the engine falls back to a label


def _document_day_first(dates: Iterable[str]) -> bool | None:
    """Day/month order for the whole document from its unambiguous numeric dates.

    True (day first) or False (month first) when the evidence agrees; None when there is
    none or it conflicts — then each date uses day-first (PK convention) if valid.
    """
    votes = set()
    for v in dates:
        if m := _NUMERIC_DATE.fullmatch(v):
            a, b = int(m[1]), int(m[3])
            if a > 12 >= b:
                votes.add(True)
            elif b > 12 >= a:
                votes.add(False)
    return votes.pop() if len(votes) == 1 else None


def _norm(text: str) -> str:
    return " ".join(text.casefold().split())


def _ascii(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z]", "", folded) or "x"


def _phone_prefix_len(original: str) -> int:
    """Leading digits kept in a phone surrogate: the country code or the trunk ``0``.

    "+92 300 ..." -> 2; "+923001234567" -> 2 (no separator: assume a 2-digit code);
    "0092 300 ..." -> 4; "0300-..." / "(042) ..." -> 1.
    """
    s = original.lstrip("( ")
    if m := re.match(r"\+(\d{1,3})(?=\D)", s):
        return len(m.group(1))
    if s.startswith("+"):
        return 2
    if m := re.match(r"00(\d{1,3})(?=\D)", s):
        return 2 + len(m.group(1))
    if s.startswith("00"):
        return 4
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

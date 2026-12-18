"""Rules for the v2 entity types (PKLI P2, ``docs/CATEGORIES_V2.md``): the v1 rules plus
shape rules (URL, IP, IBAN, card, plates) and cue rules for the rest.

A separate detector (``regex_v2``), so the v1 regex system and the shipped hybrid
(model v1.2) are unchanged. Written from ``docs/ANNOTATION_GUIDE.md`` and v2 train/dev
observations only; every cue is in ``detectors/cues.py`` and tested to occur in v2
train/dev text. The held-out eval-v2 set was not opened.

By design weak: LOCATION, OCCUPATION, EMPLOYER and GROUP without a cue, which the
learned models are expected to handle.
"""

from __future__ import annotations

from typing import ClassVar

from privymed.detectors.cues import (
    AGE_CUES,
    DEVICE_CUES,
    EMPLOYER_CUES,
    FINANCIAL_CUES,
    GOV_ID_CUES,
    GROUP_CUES,
    LOCATION_CUES,
    OCCUPATION_CUES,
    VEHICLE_CUES,
    alternation,
)
from privymed.detectors.regex import _CITIES, PRIORITY, RULES, RegexDetector, Rule, _r
from privymed.schema import EntityType

E = EntityType
_SEP = r"[ \t]*(?:No\.?|no\.?|#)?[ \t]*[:=]?[ \t]*"  # "Passport No: ", "card ", "IBAN "
_WORDS = r"[A-Za-z][A-Za-z\-]*(?:[ ][A-Za-z][A-Za-z\-]*){0,3}?"  # 1-4 words, lazy
_MONTH3 = r"(?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)"
_END = r"(?=[ \t]*(?:$|[\n,;.()/]|[ \t]{2}|[ \t]+(?:at|with|and|in|from)\b))"

RULES_V2: tuple[Rule, ...] = (
    # --- WEB: URLs and IP addresses (shape)
    # dev iteration 1: upper-case notes ("HTTPS://"); an IP before a full stop
    _r(E.WEB, r"(?i)\bhttps?://[^\s<>\"']+[^\s<>\"'.,;:)]"),
    _r(E.WEB, r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?!\d|\.\d)"),
    _r(E.WEB, r"(?i)\b[0-9a-f]{1,4}(?::[0-9a-f]{0,4}){2,7}\b"),
    # --- FINANCIAL: IBAN and card shapes; accounts and wallets after a cue
    _r(E.FINANCIAL, r"\bPK\d{2}[ ]?[A-Z]{4}(?:[ ]?\d{4}){4}\b"),
    _r(E.FINANCIAL, r"(?<![\d\-])\d{4}([ \-])\d{4}\1\d{4}\1\d{4}(?![\d\-])"),
    _r(E.FINANCIAL, rf"(?i:{alternation(FINANCIAL_CUES)}){_SEP}(?P<v>\d[\d\-]{{8,}}\d)", "v"),
    # --- GOV_ID: after a cue (passport and NICOP shapes collide with ID and CNIC)
    _r(E.GOV_ID, rf"(?i:{alternation(GOV_ID_CUES)}){_SEP}(?P<v>[A-Z0-9][A-Z0-9/\-]{{4,}}\d)", "v"),
    # --- VEHICLE: Pakistani plate shapes, and any plate-like token after a cue
    # dev iteration 1: not inside a URL, an ID ("MRN-2017-623034") or a date ("29-AUG-2020")
    _r(
        E.VEHICLE,
        rf"(?<![\w/\-])(?!{_MONTH3}-|MRN-)[A-Z]{{3}}-\d{{3,4}}(?![\w\-])"
        r"|\b[A-Z]{3} \d{2} \d{4}\b",
    ),
    _r(
        E.VEHICLE,
        rf"(?i:{alternation(VEHICLE_CUES)}){_SEP}(?P<v>[A-Z]{{2,4}}[ \-]?\d[\d \-]{{1,8}}\d)",
        "v",
    ),
    # --- DEVICE_ID: after "serial"
    _r(E.DEVICE_ID, rf"(?i:{alternation(DEVICE_CUES)}){_SEP}(?P<v>[A-Z0-9][A-Z0-9\-]{{4,}})", "v"),
    # --- AGE: after a cue, before "years"/"-year-old", or glued to a sex letter ("45M")
    _r(E.AGE, rf"(?i:\b{alternation(AGE_CUES)}){_SEP}(?P<v>\d{{1,3}}[A-Za-z]{{0,2}})\b", "v"),
    _r(E.AGE, r"\b(?P<v>\d{1,3})(?=[ \-]years?\b|-year-old\b)", "v"),
    _r(E.AGE, r"(?<![\w/])\d{1,3}[MF](?![\w/])"),
    # --- LOCATION: after Tehsil/District, or a known city after "from"
    _r(
        E.LOCATION,
        rf"(?i:\b{alternation(LOCATION_CUES)})[ \t]+"
        r"(?P<v>[A-Z][A-Za-z]+(?:[ ][A-Z][A-Za-z]+){0,2})",
        "v",
    ),
    _r(E.LOCATION, rf"\bfrom[ \t]+(?P<v>{_CITIES})\b", "v"),
    # --- GROUP, OCCUPATION, EMPLOYER: the words after a cue
    _r(
        E.GROUP,
        rf"\b(?:{alternation(GROUP_CUES)})(?:/Sect)?[ \t]*:[ \t]*(?P<v>{_WORDS}){_END}",
        "v",
    ),
    _r(
        E.OCCUPATION,
        rf"\b(?:{alternation(OCCUPATION_CUES)})[ \t]*:?[ \t]*(?P<v>{_WORDS}){_END}",
        "v",
    ),
    _r(
        E.EMPLOYER,
        rf"\b(?:{alternation(EMPLOYER_CUES)})[ \t]*:[ \t]*"
        r"(?P<v>[A-Z][\w\-]*(?:[ ][A-Z0-9][\w\-]*){0,3})",
        "v",
    ),
)

PRIORITY_V2: dict[EntityType, float] = {
    **PRIORITY,
    E.WEB: 12, E.FINANCIAL: 11, E.GOV_ID: 10, E.DEVICE_ID: 6.8, E.VEHICLE: 6.6,
    E.AGE: 4.5, E.EMPLOYER: 3.8, E.LOCATION: 2.6, E.GROUP: 2.4, E.OCCUPATION: 2.2,
}  # fmt: skip


class RegexV2Detector(RegexDetector):
    """The v1 rules plus the v2 rules, for the 19-type schema."""

    name = "regex_v2"
    rules: ClassVar[tuple[Rule, ...]] = RULES + RULES_V2
    priority: ClassVar[dict[EntityType, float]] = PRIORITY_V2

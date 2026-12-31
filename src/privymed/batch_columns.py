"""Per-column policy for tables in ``privymed-batch`` (PKLI plan, Phase 1).

Each column gets one action:

* ``text``: free text, sent to the detector (the model and rules);
* ``cell:<LABEL>``: an identifier column (name, CNIC, phone, MRN, date...): the whole
  non-empty cell is redacted as that label, without the model;
* ``keep``: copied unchanged (numbers, codes, flags).

``auto`` decides from the first rows and the header: a column whose sampled cells average at
least ``TEXT_MIN_WORDS`` words is ``text``; otherwise a header word from ``HEADER_LABELS`` (or
any header word containing "name") means ``cell``; otherwise a column with any word in its
sampled cells is ``text`` (fail safe: checked by the detector, not copied); only columns of
numbers, one-letter flags and short codes are ``keep``. A column whose sampled cells are mostly
full dates is ``cell:DATE`` whatever its header says. Auto-detection is a
heuristic and can be wrong: check the policy written to the job report, and override it
with a YAML file::

    columns:
      patient_name: cell:PATIENT
      clinical_note: text
      ward_code: keep
    default: keep          # optional: action for columns not listed (else auto)

Column names appear in the report; cell values never do.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

import yaml

from privymed.schema import EntityType, Span

TEXT_MIN_WORDS = 5
SAMPLE_ROWS = 200
PEOPLE = (EntityType.PATIENT, EntityType.STAFF)
ID_WORDS = {"id", "no", "num", "number"}
_DATE_CELL = re.compile(  # a whole cell that is one full date, with or without a time
    r"(?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/. ]\d{1,2}[-/. ]\d{4}|\d{1,2}[-/]\d{1,2}[-/]\d{2}"
    r"|\d{1,2}[ -][A-Za-z]{3,9}[ -,]{1,2}\d{2,4})(?:[T ]\d{1,2}:\d{2}.*)?"
)
_WORD = re.compile(r"[^\W\d_]{2}")  # two letters in a row, any script
# Header words (lower case, split on non-letters) that mark an identifier column.
HEADER_LABELS: dict[str, EntityType] = {
    "name": EntityType.PATIENT, "patient": EntityType.PATIENT, "surname": EntityType.PATIENT,
    "firstname": EntityType.PATIENT, "lastname": EntityType.PATIENT,
    "father": EntityType.PATIENT, "guardian": EntityType.PATIENT, "kin": EntityType.PATIENT,
    "doctor": EntityType.STAFF, "physician": EntityType.STAFF, "consultant": EntityType.STAFF,
    "nurse": EntityType.STAFF, "surgeon": EntityType.STAFF,
    "cnic": EntityType.CNIC, "nic": EntityType.CNIC,
    "phone": EntityType.PHONE, "mobile": EntityType.PHONE, "cell": EntityType.PHONE,
    "contact": EntityType.PHONE, "tel": EntityType.PHONE,
    "email": EntityType.EMAIL,
    "mrn": EntityType.ID, "passport": EntityType.GOV_ID, "ntn": EntityType.GOV_ID,
    "licence": EntityType.GOV_ID, "license": EntityType.GOV_ID,
    "address": EntityType.ADDRESS, "street": EntityType.ADDRESS,
    "city": EntityType.LOCATION, "location": EntityType.LOCATION,
    "village": EntityType.LOCATION, "chak": EntityType.LOCATION,
    "tehsil": EntityType.LOCATION, "district": EntityType.LOCATION,
    "town": EntityType.LOCATION, "zip": EntityType.LOCATION,
    "postcode": EntityType.LOCATION, "postal": EntityType.LOCATION,
    "iban": EntityType.FINANCIAL, "account": EntityType.FINANCIAL,
    "vehicle": EntityType.VEHICLE,
    "url": EntityType.WEB, "website": EntityType.WEB,
    "religion": EntityType.GROUP, "sect": EntityType.GROUP, "caste": EntityType.GROUP,
    "biradari": EntityType.GROUP, "tribe": EntityType.GROUP, "ethnicity": EntityType.GROUP,
    "mother": EntityType.PATIENT, "husband": EntityType.PATIENT, "wife": EntityType.PATIENT,
    "spouse": EntityType.PATIENT, "son": EntityType.PATIENT, "daughter": EntityType.PATIENT,
    "relative": EntityType.PATIENT, "donor": EntityType.PATIENT,
    "nicop": EntityType.GOV_ID, "bform": EntityType.GOV_ID, "ssn": EntityType.ID,
    "dob": EntityType.DATE, "birth": EntityType.DATE, "date": EntityType.DATE,
    "admitted": EntityType.DATE, "discharged": EntityType.DATE,
    "hospital": EntityType.HOSPITAL, "clinic": EntityType.HOSPITAL,
}  # fmt: skip


def parse_action(action: str) -> str:
    """Validate a column action from the command line: text, keep or cell:<LABEL>."""
    if action in ("text", "keep"):
        return action
    if action.startswith("cell:") and action[5:] in EntityType.__members__:
        return action
    raise SystemExit(f"unknown column action {action!r}: use text, keep or cell:<LABEL>")


def header_label(name: str) -> EntityType | None:
    """Entity type a column header names ("Patient Name" -> PATIENT), or None."""
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)  # "PatientName" -> "Patient Name"
    words = [w for w in re.split(r"[^a-z]+", spaced.lower()) if w]
    labels = [HEADER_LABELS[w] for w in words if w in HEADER_LABELS]
    # A person word often only says whose value it is: "patient_phone", "father_cnic".
    for label in labels:
        if label not in PEOPLE:
            return label
    if labels:
        # "patient_id", "doctor no": a record number about a person, not a name
        return EntityType.ID if ID_WORDS & set(words) else labels[0]
    if any("name" in w for w in words):  # "fullname", "patientname", "nameoffather"
        return EntityType.PATIENT
    return None


def looks_like_dates(sample: Sequence[str]) -> bool:
    """At least half of the sampled non-empty cells are one full date."""
    filled = [v.strip() for v in sample if v.strip()]
    return bool(filled) and 2 * sum(bool(_DATE_CELL.fullmatch(v)) for v in filled) >= len(filled)


def auto_action(name: str, sample: Sequence[str]) -> str:
    """Choose an action for a column from its header and sampled cells; unsure means text."""
    # Long cells are free text whatever the header says ("nurse_comment" is not a name).
    filled = [v for v in sample if v.strip()]
    if filled and sum(len(v.split()) for v in filled) / len(filled) >= TEXT_MIN_WORDS:
        return "text"
    label = header_label(name)
    if label is not None:
        return f"cell:{label.value}"
    if looks_like_dates(filled):  # "visit", "seen_on": the detector is not needed
        return f"cell:{EntityType.DATE.value}"
    # Fail safe: any sampled cell with a word (two letters in a row) goes to the detector, so
    # an unknown column of names or remarks is checked, not copied. Only columns of numbers,
    # one-letter flags and short codes ("C12.3") are kept.
    if any(_WORD.search(v) for v in filled):
        return "text"
    return "keep"


def decide(
    names: Sequence[str],
    sample_rows: Sequence[Sequence[str]],
    text_columns: Sequence[str] | None = None,
    policy_file: str | None = None,
) -> dict[str, str]:
    """Action per column. ``text_columns`` (``--columns``): those are text, the rest keep."""
    if text_columns is not None:
        missing = [c for c in text_columns if c not in names]
        if missing:
            raise SystemExit(f"columns not in the CSV header: {missing}")
        return {n: "text" if n in text_columns else "keep" for n in names}
    listed: dict[str, str] = {}
    default: str | None = None
    if policy_file:
        data = yaml.safe_load(Path(policy_file).read_text(encoding="utf-8")) or {}
        listed = {str(k): parse_action(str(v)) for k, v in (data.get("columns") or {}).items()}
        unknown = [c for c in listed if c not in names]
        if unknown:
            raise SystemExit(f"policy names columns not in the CSV header: {unknown}")
        default = parse_action(str(data["default"])) if data.get("default") else None
    out = {}
    for i, name in enumerate(names):
        if name in listed:
            out[name] = listed[name]
        elif default is not None:
            out[name] = default
        else:
            out[name] = auto_action(name, [r[i] for r in sample_rows if i < len(r)])
    return out


def cell_span(value: str, label: EntityType) -> list[Span]:
    """The whole cell, without surrounding whitespace, as one span (none if blank)."""
    stripped = value.strip()
    if not stripped:
        return []
    start = value.index(stripped)
    return [Span(start=start, end=start + len(stripped), label=label, source="column")]

"""Test-OOD generation by "planted values" (Milestone 2b).

Why this design: test-OOD must measure how the systems cope with document *styles* and
value *formats* they have never seen, and its gold labels must not lean towards any of the
systems being evaluated. If the evaluated detectors pre-labelled the notes and a human only
corrected them, the annotator would be anchored to the detectors' output and PII that every
detector misses would tend to be missed in the gold as well.

So the gold comes from a process independent of every detector:

1. ``EntityFactory`` draws the fictional values first (names, dates, phones, ...). About half
   use formats that the v1 generator never produces (``OOD_FORMATS``), and hospital names
   come from the test-only core pool.
2. Qwen (local, via Ollama) writes a note in one of ``STYLES`` — styles absent from the 29
   v1 template families — embedding every value verbatim and instructed to add no other PII.
3. Gold spans are the exact, whole-token occurrences of the planted values. A note whose
   values are not all present verbatim is regenerated (up to ``MAX_ATTEMPTS``) or dropped.
4. The owner then reviews every note: confirms the planted spans and adds any extra PII
   Qwen invented (``ood_review`` flags candidates). A blind sample, labelled from scratch
   before seeing any flags, measures how much a reviewer misses.

The generator writes **drafts**; the set is frozen (hashed manifest) only after review.
No system is tuned on this data: all evaluated configurations were pre-registered before
it was generated (``configs/selected_models.yaml``).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import random
import re
import string
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from privymed.config import find_repo_root
from privymed.data_generation import pools
from privymed.data_generation.dataset import split_pools
from privymed.data_generation.entities import EntityFactory, Person
from privymed.io import write_documents
from privymed.logging_utils import get_logger, setup_logging
from privymed.schema import Document, EntityType, Span

log = get_logger(__name__)
E = EntityType
DEFAULT_OUT = Path("data/synthetic/ood_v1/draft.jsonl")
DRAFT_MANIFEST = Path("data/manifests/ood_v1_draft.json")
PROMPT_VERSION = "ood-gen-v1.1"  # v1.1: M2b review fixes (formats, cast, voice memo)
MAX_ATTEMPTS = 4

# Document styles absent from the v1 template families (see families.py).
STYLES: dict[str, str] = {
    "telemedicine": "transcript of a telemedicine video consultation, as dialogue lines "
    "('Doctor:' / 'Patient:'), with a short summary at the end",
    "whatsapp": "informal WhatsApp group chat between hospital doctors discussing a "
    "patient, with timestamps like [08:14] and abbreviations",
    "operation": "operation note written by a surgeon (procedure, findings, closure, "
    "post-operative plan)",
    "ambulance": "ambulance / emergency medical services run report (call details, scene "
    "findings, vitals en route, handover)",
    "ed_triage": "emergency department triage note in clipped clinical shorthand",
    "death_review": "mortality review narrative prepared for a hospital audit meeting",
    "medicolegal": "medico-legal report prepared for the police after an injury",
    "psychiatry": "psychiatric assessment (history, mental state examination, risk, plan)",
    "complaint": "letter of complaint written by the patient (first person) to the "
    "hospital's patient relations office",
    "pharmacy_log": "pharmacy dispensing log entry with several line items and a pharmacist's note",
    "vaccination": "vaccination record card with doses, batch remarks and next due dates",
    "physio_diary": "physiotherapy home-exercise diary with dated progress entries",
    "voice_memo": "raw speech-to-text dictation of a clinic letter: lowercase sentences, "
    "almost no punctuation, filler words like 'um' and 'full stop' - but the details listed "
    "below must still be copied exactly as written, including their capital letters",
    "roman_urdu": "ward handover written in Roman Urdu mixed with English medical terms",
    "fitness_cert": "medical fitness / sick-leave certificate for an employer",
    "consent_record": "research study enrolment and consent record",
    "labour_record": "labour ward / delivery record summary",
    "home_visit": "community home-care visit log by a lady health worker",
}

_MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)  # fmt: skip


# ------------------------------------------------------------------ OOD value formats
def _ordinal(day: int) -> str:
    if 11 <= day % 100 <= 13:
        return "th"
    return {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")


def ood_date(d: dt.date, rng: random.Random) -> tuple[str, str]:
    """Date formats the v1 generator never produces (``entities.DATE_FORMATS``)."""
    mon = _MONTHS[d.month - 1]
    options = [
        ("ood_ordinal_of", f"{d.day}{_ordinal(d.day)} of {mon}, {d.year}"),
        ("ood_mon_dash_y", f"{mon[:3]}-{d.day:02d}-{d.year}"),
        ("ood_d_mon_yy_upper", f"{d.day:02d} {mon[:3].upper()} {d.year % 100:02d}"),
        ("ood_ymd_dot", f"{d.year}.{d.month:02d}.{d.day:02d}"),
        ("ood_ymd_slash", f"{d.year}/{d.month:02d}/{d.day:02d}"),
    ]
    return rng.choice(options)


def ood_phone(rng: random.Random) -> tuple[str, str]:
    p = rng.choice(pools.PK_MOBILE_PREFIXES)
    n = "".join(rng.choice(string.digits) for _ in range(7))
    options = [
        ("ood_intl_paren", f"+92 ({p}) {n}"),
        ("ood_00_intl", f"0092-{p}-{n}"),
        ("ood_no_plus", f"92-{p}-{n}"),
        ("ood_compact_paren", f"+92({p}){n}"),
        ("ood_slash", f"0{p}/{n}"),
    ]
    return rng.choice(options)


def ood_cnic(rng: random.Random) -> tuple[str, str]:
    head = "".join(rng.choice(string.digits) for _ in range(5))
    mid = "".join(rng.choice(string.digits) for _ in range(7))
    last = rng.choice(string.digits)
    return rng.choice([("ood_slash", f"{head}/{mid}/{last}"), ("ood_dot", f"{head}.{mid}.{last}")])


def ood_record_id(rng: random.Random) -> tuple[str, str]:
    def d(n: int) -> str:
        return "".join(rng.choice(string.digits) for _ in range(n))

    def letters(n: int) -> str:
        return "".join(rng.choice(string.ascii_uppercase) for _ in range(n))

    year = str(rng.randint(2018, 2026))
    options = [
        ("ood_letters_groups", f"{letters(2)}-{d(3)}-{d(4)}"),
        ("ood_year_letters", f"{year}/{letters(3)}/{d(5)}"),
        ("ood_spaced_groups", f"{d(3)} {d(3)} {d(3)}"),
        ("ood_dotted", f"{d(2)}.{d(3)}.{d(3)}"),
    ]
    return rng.choice(options)


def ood_email(person: Person, rng: random.Random) -> tuple[str, str]:
    first = re.sub(r"[^a-z]", "", person.first.lower()) or "user"
    last = re.sub(r"[^a-z]", "", person.last.lower()) or "mail"
    options = [
        ("ood_subdomain", f"{first}.{last}@mail.{rng.choice(['nhs-pk', 'uni', 'health'])}.edu.pk"),
        ("ood_plus_tag", f"{first[0]}{last}+clinic@gmail.com"),
        ("ood_upper", f"{first.upper()}.{last[0].upper()}@YAHOO.COM"),
    ]
    return rng.choice(options)


def ood_name(person: Person, rng: random.Random) -> tuple[str, str]:
    options = [
        ("ood_last_upper_first", f"{person.last.upper()} {person.first}"),
        ("ood_first_initial", f"{person.first} {person.last[0]}."),
    ]
    return rng.choice(options)


def ood_address(rng: random.Random) -> tuple[str, str]:
    """Pakistani addresses in orders / abbreviations the v1 templates never use."""
    city, _, localities = rng.choice(pools.PK_CITIES)
    loc = rng.choice(localities)
    n, street = rng.randint(1, 999), rng.randint(1, 60)
    options = [
        ("ood_addr_reversed", f"{city}, {loc}, Street {street}, House {n}"),
        ("ood_addr_slash", f"H.{n}/{street}, {loc}, {city}"),
    ]
    return rng.choice(options)


def ood_hospital(name: str) -> tuple[str, str]:
    return "ood_hosp_upper", name.upper()


# ------------------------------------------------------------------ planting
@dataclass(frozen=True)
class Planted:
    label: EntityType
    text: str
    fmt: str
    role: str  # how the prompt describes it


def draw_values(factory: EntityFactory, rng: random.Random, ood_share: float) -> list[Planted]:
    """A cast and its details for one note, redrawn until unambiguous (see ``ambiguous``)."""
    for _ in range(50):
        values = _draw_once(factory, rng, ood_share)
        if not ambiguous(values):
            return values
    raise RuntimeError("could not draw an unambiguous cast")  # pragma: no cover


def ambiguous(values: Sequence[Planted]) -> bool:
    """True if a gold label would be ambiguous: two different people share a name word, or
    a value occurs as a whole token inside another value of a different type (other than an
    email address, whose span is kept as the longer one)."""
    people = [v for v in values if v.label in (E.PATIENT, E.STAFF)]
    words = [{w.casefold() for w in re.findall(r"[^\W\d_]{2,}", v.text)} for v in people]
    for i in range(len(words)):
        for j in range(i + 1, len(words)):
            if words[i] & words[j]:
                return True
    for a in values:
        for b in values:
            if a is b or a.label is b.label or b.label is E.EMAIL:
                continue
            if re.search(r"(?<![\w])" + re.escape(a.text) + r"(?![\w])", b.text, re.IGNORECASE):
                return True
    return False


def _draw_once(factory: EntityFactory, rng: random.Random, ood_share: float) -> list[Planted]:
    """4-9 values, about ``ood_share`` of them in OOD formats."""

    def use_ood() -> bool:
        return rng.random() < ood_share

    out: list[Planted] = []
    patient = factory.person()
    fmt, text = ood_name(patient, rng) if use_ood() else _v(factory.patient_name(patient))
    out.append(Planted(E.PATIENT, text, fmt, "patient name"))
    for k in range(rng.choice([1, 1, 2])):
        staff = factory.person()
        fmt, text = ood_name(staff, rng) if use_ood() else _v(factory.staff_name(staff))
        out.append(Planted(E.STAFF, text, fmt, "clinician name" + (" (second)" if k else "")))
    for k in range(rng.choice([1, 2, 2, 3])):
        kind = "dob" if k == 0 and rng.random() < 0.4 else "visit"
        d = factory.random_date(kind)  # type: ignore[arg-type]
        fmt, text = ood_date(d, rng) if use_ood() else _v(factory.format_date(d))
        out.append(Planted(E.DATE, text, fmt, "date of birth" if kind == "dob" else "date"))
    # (probability, label, prompt role); each value drawn only if selected
    optional = [
        (0.7, E.PHONE, "phone number"),
        (0.35, E.EMAIL, "email address"),
        (0.4, E.CNIC, "CNIC (national ID) number"),
        (0.55, E.ID, "hospital record number"),
        (0.45, E.ADDRESS, "home address"),
        (0.75, E.HOSPITAL, "hospital or clinic name"),
    ]
    for prob, label, role in optional:
        if rng.random() >= prob:
            continue
        if label is E.PHONE:
            fmt, text = ood_phone(rng) if use_ood() else _v(factory.phone())
        elif label is E.EMAIL:
            fmt, text = ood_email(patient, rng) if use_ood() else _v(factory.email(patient))
        elif label is E.CNIC:
            fmt, text = ood_cnic(rng) if use_ood() else _v(factory.cnic(patient.gender))
        elif label is E.ID:
            fmt, text = ood_record_id(rng) if use_ood() else _v(factory.record_id())
        elif label is E.ADDRESS:
            fmt, text = ood_address(rng) if use_ood() else _v(factory.address())
        else:
            name = factory.hospital().text
            fmt, text = ood_hospital(name) if use_ood() else ("full", name)
        out.append(Planted(label, text, fmt, role))
    # Distinct texts only (a repeated value would make gold occurrences ambiguous).
    seen: set[str] = set()
    unique: list[Planted] = []
    for item in out:
        if item.text.casefold() not in seen:
            seen.add(item.text.casefold())
            unique.append(item)
    return unique


def _v(value: Any) -> tuple[str, str]:
    return value.fmt, value.text


def build_prompt(style: str, planted: Sequence[Planted]) -> list[dict[str, str]]:
    lines = "\n".join(f'- {p.role}: "{p.text}"' for p in planted)
    user = (
        f"Write a {STYLES[style]}.\n\n"
        "Use EXACTLY these fictional details. Copy each one character for character - same "
        "spelling, capital letters, punctuation and spacing - and use every one at least once:\n"
        f"{lines}\n\n"
        "Do not add any other personal names, dates, phone numbers, email addresses, ID "
        "numbers, addresses or hospital names. Refer to anyone else by role only (for "
        "example 'the nurse', 'his brother').\n"
        "Write 120 to 250 words. Output only the document text: no title line, no markdown, "
        "no explanations."
    )
    system = (
        "You write realistic but entirely fictional clinical-style documents used to test "
        "de-identification software. All details are invented."
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def locate(text: str, planted: Sequence[Planted]) -> list[Span] | None:
    """Gold spans: every whole-token occurrence of each planted value; None if one is absent.

    An occurrence inside a longer planted occurrence (a name inside an email) is dropped.
    """
    found: list[Span] = []
    for p in planted:
        pattern = re.compile(r"(?<![\w])" + re.escape(p.text) + r"(?![\w])")
        hits = [Span(start=m.start(), end=m.end(), label=p.label, source="planted", fmt=p.fmt)
                for m in pattern.finditer(text)]  # fmt: skip
        if not hits:
            return None
        found.extend(hits)
    found.sort(key=lambda s: (-(s.end - s.start), s.start))
    kept: list[Span] = []
    for s in found:
        if not any(s.overlaps(k) for k in kept):
            kept.append(s)
    return sorted(kept, key=lambda s: s.start)


def clean_output(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```\w*\n|\n```$", "", text).strip()
    return text


def acceptable(text: str) -> bool:
    words = len(text.split())
    return 60 <= words <= 450 and "**" not in text and not text.lstrip().startswith("#")


# ------------------------------------------------------------------ generation
def note_plan(
    cfg: dict[str, Any], i: int, styles: Sequence[str], cores: Sequence[str] | None = None
) -> tuple[str, int, list[Planted]]:
    """Note ``i``'s style, seed and planted values. Drawn from the note's own seed before any
    LLM call, so they can be recomputed exactly (e.g. for dropped notes) without the model."""
    if cores is None:
        cores = split_pools(int(cfg["split_seed"]))["test_id"]["hospital_cores"]
    style = styles[i % len(styles)]
    doc_seed = int(cfg["seed"]) * 100_003 + i
    rng = random.Random(doc_seed)
    factory = EntityFactory(seed=doc_seed, pk_ratio=float(cfg["pk_ratio"]), hospital_cores=cores)
    return style, doc_seed, draw_values(factory, rng, float(cfg["ood_format_share"]))


def dropped_breakdown(cfg: dict[str, Any], kept: dict[str, int]) -> dict[str, Any]:
    """Counts for the notes the generator dropped, by style and by value format.

    ``kept`` maps each kept doc id to its ``n_planted`` metadata; every kept note's plan is
    recomputed and must match it, which checks that the recomputation is faithful. Only counts
    are returned. Which value made a note fail was not logged and cannot be recovered."""
    styles = sorted(STYLES)
    cores = split_pools(int(cfg["split_seed"]))["test_id"]["hospital_cores"]
    per_style: dict[str, dict[str, int]] = {
        s: {"requested": 0, "kept": 0, "dropped": 0} for s in styles
    }
    dropped: list[Planted] = []
    kept_values = kept_ood = 0
    for i in range(int(cfg["size"])):
        style, _seed, planted = note_plan(cfg, i, styles, cores)
        doc_id = f"ood_v1_{i:04d}"
        per_style[style]["requested"] += 1
        if doc_id in kept:
            if kept[doc_id] != len(planted):
                raise ValueError(f"{doc_id}: recomputed planted values do not match the draft")
            per_style[style]["kept"] += 1
            kept_values += len(planted)
            kept_ood += sum(v.fmt.startswith("ood_") for v in planted)
        else:
            per_style[style]["dropped"] += 1
            dropped.extend(planted)
    by_type: dict[str, dict[str, int]] = {}
    for v in dropped:
        row = by_type.setdefault(v.label.value, {"values": 0, "ood_format": 0})
        row["values"] += 1
        row["ood_format"] += v.fmt.startswith("ood_")
    n_ood = sum(v.fmt.startswith("ood_") for v in dropped)
    return {
        "requested": int(cfg["size"]),
        "kept": sum(r["kept"] for r in per_style.values()),
        "dropped": sum(r["dropped"] for r in per_style.values()),
        "per_style": per_style,
        # Values (not spans: a value can occur more than once) for comparison, totals only.
        "kept_values": {"values": kept_values, "ood_format": kept_ood},
        "dropped_values": {
            "values": len(dropped),
            "ood_format": n_ood,
            "v1_format": len(dropped) - n_ood,
            "by_type": dict(sorted(by_type.items())),
        },
    }


def generate(config_path: Path, out_path: Path, limit: int | None = None) -> dict[str, Any]:
    from privymed.detectors.llm import DEFAULT_MODEL, _get, _post

    root = find_repo_root()
    cfg = yaml.safe_load((root / config_path).read_text(encoding="utf-8"))
    n = int(cfg["size"]) if limit is None else limit
    model = cfg.get("model", DEFAULT_MODEL)
    digest = next(
        (m["digest"] for m in _get("/api/tags")["models"] if m["name"] == model), "unknown"
    )
    cores = split_pools(int(cfg["split_seed"]))["test_id"]["hospital_cores"]
    styles = sorted(STYLES)
    docs: list[Document] = []
    stats = {"attempts": 0, "dropped": 0, "missing_value_retries": 0, "format_retries": 0}
    t0 = time.perf_counter()
    for i in range(n):
        style, doc_seed, planted = note_plan(cfg, i, styles, cores)
        doc = None
        for attempt in range(MAX_ATTEMPTS):
            stats["attempts"] += 1
            resp = _post("/api/chat", {
                "model": model,
                "messages": build_prompt(style, planted),
                "stream": False,
                "think": False,
                "options": {"temperature": float(cfg["temperature"]),
                            "seed": doc_seed + 7919 * attempt, "num_predict": 900},
            })  # fmt: skip
            text = clean_output(resp["message"]["content"])
            if not acceptable(text):
                stats["format_retries"] += 1
                continue
            spans = locate(text, planted)
            if spans is None:
                stats["missing_value_retries"] += 1
                continue
            doc = Document(
                doc_id=f"ood_v1_{i:04d}",
                text=text,
                spans=tuple(spans),
                metadata={"style": style, "seed": doc_seed, "attempt": attempt,
                          "n_planted": len(planted), "status": "draft"},
            )  # fmt: skip
            break
        if doc is None:
            stats["dropped"] += 1
            log.info("note %d (%s) dropped after %d attempts", i, style, MAX_ATTEMPTS)
            continue
        docs.append(doc)
        if (i + 1) % 10 == 0:
            log.info("%d/%d notes, %d kept, %.0f s", i + 1, n, len(docs), time.perf_counter() - t0)
    write_documents(root / out_path, docs)
    from privymed.data_generation.dataset import sha256_file
    from privymed.evaluation.runner import _git_state

    draft_sha = sha256_file(root / out_path)
    record = {
        "git": _git_state(root),
        "draft_path": Path(out_path).as_posix(),
        "draft_sha256": draft_sha,
        "prompt_version": PROMPT_VERSION,
        "model": model,
        "model_digest": digest,
        "config": cfg,
        "requested": n,
        "kept": len(docs),
        "stats": stats,
        "seconds": round(time.perf_counter() - t0, 1),
        "styles": {s: sum(d.metadata["style"] == s for d in docs) for s in styles},
        "ood_format_spans": sum(
            1 for d in docs for s in d.spans if (s.fmt or "").startswith("ood_")
        ),
        "gold_spans": sum(len(d.spans) for d in docs),
    }
    (root / out_path).with_suffix(".record.json").write_text(
        json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    if Path(out_path) == DEFAULT_OUT:  # review M2b-M5: the drafts are test data too
        manifest = {
            "version": "ood_v1_draft",
            "files": {"ood_draft": {"path": DEFAULT_OUT.as_posix(), "sha256": draft_sha}},
            "note": "unreviewed test-OOD drafts; guarded like a test split",
        }
        (root / DRAFT_MANIFEST).parent.mkdir(parents=True, exist_ok=True)
        (root / DRAFT_MANIFEST).write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
    return record


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Generate test-OOD draft notes (Milestone 2b).")
    parser.add_argument("--config", type=Path, default=Path("configs/data_ood_v1.yaml"))
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--limit", type=int, help="generate only N notes (trial)")
    args = parser.parse_args(argv)
    setup_logging("INFO")
    record = generate(args.config, args.out, args.limit)
    print(json.dumps({k: v for k, v in record.items() if k != "config"}, indent=1))


if __name__ == "__main__":
    main()

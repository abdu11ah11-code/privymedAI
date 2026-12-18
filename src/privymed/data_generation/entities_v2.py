"""Value pools and generators for the v2 entity types (PKLI P2, ``docs/CATEGORIES_V2.md``).

Synthetic only. Every number is invented: card numbers and IBANs carry deliberately invalid
check digits or test ranges, plates and serials are random. Closed word lists (villages,
tehsils, districts, occupations, employers, religions, sects, castes, ethnicities) are
public category words, not personal data; they are partitioned across the train / dev /
held-out splits like hospital names (``dataset.split_pools``), so a held-out score is not a
memorisation score.

Boundaries follow ``docs/ANNOTATION_GUIDE.md``: an AGE span is the number only (``72`` in
``72-year-old``); labels such as ``Passport No:`` are never part of a span.
"""

from __future__ import annotations

import string
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from privymed.schema import EntityType

if TYPE_CHECKING:  # avoid a circular import: entities imports this module
    from privymed.data_generation.entities import EntityFactory, Value

# ------------------------------------------------------------------ closed pools
VILLAGES: tuple[str, ...] = (
    "Chak 45/12-L", "Chak 7/GD", "Chak 102 RB", "Chak 36 SB", "Chak 213/EB", "Chak 9-A",
    "Basti Malook", "Kot Addu", "Pindi Bhattian", "Mouza Sultanpur", "Dhok Ratta", "Goth Allah Bux",
    "Jhok Utra", "Kotli Loharan", "Bhai Pheru", "Thatta Ghulamka", "Dera Bakha", "Mian Channu",
    "Kallar Kahar", "Chak Jhumra", "Haveli Bahadur Shah", "Basti Lal Shah", "Mohra Korchashm",
    "Goth Haji Khan", "Pind Dadan Khan", "Kot Momin", "Jalalpur Jattan", "Chak Beli Khan",
)  # fmt: skip
TEHSILS: tuple[str, ...] = (
    "Depalpur", "Chunian", "Pattoki", "Ferozwala", "Kamoke", "Wazirabad", "Daska", "Sambrial",
    "Shakargarh", "Pasrur", "Kabirwala", "Jahanian", "Shujabad", "Jalalpur Pirwala", "Taunsa",
    "Kot Chutta", "Fortabbas", "Hasilpur", "Liaqatpur", "Khanpur", "Kharian", "Sarai Alamgir",
    "Gojra", "Kamalia", "Chichawatni", "Arifwala", "Burewala", "Mailsi",
)  # fmt: skip
DISTRICTS: tuple[str, ...] = (
    "Okara", "Kasur", "Sheikhupura", "Gujranwala", "Sialkot", "Narowal", "Khanewal", "Multan",
    "Dera Ghazi Khan", "Bahawalnagar", "Bahawalpur", "Rahim Yar Khan", "Gujrat", "Toba Tek Singh",
    "Sahiwal", "Pakpattan", "Vehari", "Lodhran", "Muzaffargarh", "Layyah", "Bhakkar", "Mianwali",
    "Chakwal", "Jhelum", "Attock", "Hafizabad", "Mandi Bahauddin", "Nankana Sahib",
)  # fmt: skip
OCCUPATIONS: tuple[str, ...] = (
    "farmer", "school teacher", "rickshaw driver", "shopkeeper", "tailor", "electrician",
    "brick kiln worker", "security guard", "banker", "army officer", "police constable",
    "lady health worker", "factory worker", "carpenter", "truck driver", "clerk", "mason",
    "housemaid", "plumber", "software engineer", "street vendor", "barber", "cook", "accountant",
    "chowkidar", "dairy farmer", "college lecturer", "welder",
)  # fmt: skip
EMPLOYERS: tuple[str, ...] = (
    "WAPDA", "Punjab Police", "Pakistan Railways", "PTCL", "Sui Northern Gas", "Fauji Fertilizer",
    "Nishat Mills", "Pak Army", "Punjab Education Department", "Lahore Electric Supply Company",
    "Pakistan Post", "Habib Bank", "National Bank of Pakistan", "Attock Refinery", "K-Electric",
    "Engro Foods", "Interloop", "Pakistan Steel Mills", "Sapphire Textiles", "Jazz",
    "Rescue 1122", "Pakistan Tobacco Company", "Gourmet Bakers", "Crescent Sugar Mills",
)  # fmt: skip
RELIGIONS: tuple[str, ...] = (
    "Muslim", "Christian", "Hindu", "Sikh", "Ahmadi", "Parsi", "Bahai", "Kalasha",
)  # fmt: skip
SECTS: tuple[str, ...] = (
    "Sunni", "Shia", "Ismaili", "Bohra", "Deobandi", "Barelvi", "Ahl-e-Hadith", "Ithna Ashari",
)  # fmt: skip
CASTES: tuple[str, ...] = (
    "Arain", "Jatt", "Rajput", "Gujjar", "Kamboh", "Mochi", "Kumhar", "Lohar", "Mirasi",
    "Musalli", "Teli", "Julaha", "Dogar", "Sial", "Khokhar", "Bhatti", "Awan", "Syed",
    "Qureshi", "Mughal",  # also surnames: inside a name they are PATIENT, not GROUP
)  # fmt: skip
ETHNICITIES: tuple[str, ...] = (
    "Pashtun", "Baloch", "Sindhi", "Punjabi", "Saraiki", "Hazara", "Kashmiri", "Muhajir",
    "Brahui", "Hindko-speaking", "Balti", "Chitrali", "Makrani", "Kalash",
)  # fmt: skip
DEVICE_MAKERS: tuple[str, ...] = (
    "Medtronic", "Abbott", "Boston Scientific", "Biotronik", "Dexcom", "Cochlear", "Fresenius",
    "Baxter", "Philips", "ResMed", "Omron", "Roche",
)  # fmt: skip
URL_HOSTS: tuple[str, ...] = (
    "portal.example-health.pk", "records.example-hospital.org.pk", "telehealth.example.pk",
    "my.example-clinic.com", "lab.example-diagnostics.pk", "pay.example-hospital.pk",
    "meet.example-telemed.com", "files.example-records.org",
)  # fmt: skip

POOL_NAMES: tuple[str, ...] = (
    "villages", "tehsils", "districts", "occupations", "employers", "religions", "sects",
    "castes", "ethnicities",
)  # fmt: skip
FULL_POOLS: dict[str, tuple[str, ...]] = {
    "villages": VILLAGES, "tehsils": TEHSILS, "districts": DISTRICTS,
    "occupations": OCCUPATIONS, "employers": EMPLOYERS, "religions": RELIGIONS,
    "sects": SECTS, "castes": CASTES, "ethnicities": ETHNICITIES,
}  # fmt: skip


@dataclass(frozen=True)
class V2Pools:
    """The closed pools one split may draw from (``FULL_POOLS`` when not split)."""

    lists: dict[str, tuple[str, ...]]

    @classmethod
    def full(cls) -> V2Pools:
        return cls(dict(FULL_POOLS))


# ------------------------------------------------------------------ generators
def _digits(f: EntityFactory, n: int) -> str:
    return "".join(f.rng.choice(string.digits) for _ in range(n))


def _letters(f: EntityFactory, n: int) -> str:
    return "".join(f.rng.choice(string.ascii_uppercase) for _ in range(n))


def _pick(f: EntityFactory, options: Sequence[tuple[str, str]]) -> tuple[str, str]:
    return f.rng.choice(tuple(options))


def make(f: EntityFactory, kind: str, value_cls: type[Value]) -> Value:
    """One synthetic value of slot ``kind`` (see ``SLOT_KINDS``)."""
    rng, lists = f.rng, f.v2.lists if f.v2 else FULL_POOLS
    E = EntityType
    match kind:
        case "passport":
            return value_cls(f"{_letters(f, 2)}{_digits(f, 7)}", E.GOV_ID, "passport")
        case "nicop":
            text = f"{rng.randint(1, 7)}{_digits(f, 4)}-{_digits(f, 7)}-{rng.randint(0, 9)}"
            return value_cls(text, E.GOV_ID, "nicop")
        case "bform":
            text = f"{rng.randint(1, 7)}{_digits(f, 4)}-{_digits(f, 7)}-{rng.randint(0, 9)}"
            return value_cls(text, E.GOV_ID, "bform")
        case "ntn":
            fmt, text = _pick(f, (("ntn_dash", f"{_digits(f, 7)}-{_digits(f, 1)}"),
                                  ("ntn_plain", _digits(f, 8))))  # fmt: skip
            return value_cls(text, E.GOV_ID, fmt)
        case "licence":
            city = rng.choice(("LHR", "KHI", "ISB", "RWP", "FSD", "MUL", "PSH"))
            fmt, text = _pick(f, (
                ("licence_city", f"{city}-{_digits(f, 5)}-{rng.randint(2010, 2025)}"),
                ("licence_digits", f"{_digits(f, 5)}/{_digits(f, 2)}"),
            ))  # fmt: skip
            return value_cls(text, E.GOV_ID, fmt)
        case "iban":  # "00" check digits: never a valid IBAN
            bank = rng.choice(("HABB", "MEZN", "UNIL", "ALFH", "BAHL", "NBPA"))
            body = _digits(f, 16)
            fmt, text = _pick(f, (
                ("iban_spaced", f"PK00 {bank} {' '.join(body[i:i + 4] for i in range(0, 16, 4))}"),
                ("iban_plain", f"PK00{bank}{body}"),
            ))  # fmt: skip
            return value_cls(text, E.FINANCIAL, fmt)
        case "account":
            fmt, text = _pick(f, (
                ("acct_dash", f"{_digits(f, 4)}-{_digits(f, 7)}-{_digits(f, 2)}"),
                ("acct_plain", _digits(f, rng.randint(10, 14))),
            ))  # fmt: skip
            return value_cls(text, E.FINANCIAL, fmt)
        case "card":  # test-card ranges with random tails (Luhn not satisfied on purpose)
            head = rng.choice(("4000", "5100", "6011"))
            groups = [head, _digits(f, 4), _digits(f, 4), _digits(f, 4)]
            fmt, text = _pick(f, (("card_spaced", " ".join(groups)),
                                  ("card_dash", "-".join(groups))))  # fmt: skip
            return value_cls(text, E.FINANCIAL, fmt)
        case "wallet":
            return value_cls(f"03{_digits(f, 2)}{_digits(f, 7)}", E.FINANCIAL, "wallet")
        case "vehicle":
            fmt, text = _pick(f, (
                ("plate_dash", f"{rng.choice(('LEA', 'LEB', 'LEC', 'LED', 'LEF', 'RIA', 'FDA'))}-{_digits(f, 4)}"),
                ("plate_year", f"{rng.choice(('LEB', 'LEC', 'LED'))} {rng.randint(10, 25)} {_digits(f, 4)}"),
                ("plate_city", f"{rng.choice(('ICT', 'KHI', 'MNA', 'SGA', 'GAA'))}-{_digits(f, 3)}"),
                ("plate_bike", f"{rng.choice(('LRL', 'LRM', 'MLD'))}-{_digits(f, 4)}"),
            ))  # fmt: skip
            return value_cls(text, E.VEHICLE, fmt)
        case "url":
            host = rng.choice(URL_HOSTS)
            fmt, text = _pick(f, (
                ("url_record", f"https://{host}/patient/{_digits(f, 6)}"),
                ("url_report", f"https://{host}/reports?id={_letters(f, 2)}{_digits(f, 6)}"),
                ("url_meet", f"https://{host}/room/{_letters(f, 3).lower()}-{_digits(f, 4)}"),
            ))  # fmt: skip
            return value_cls(text, E.WEB, fmt)
        case "ip":  # documentation ranges (RFC 5737 / RFC 3849)
            fmt, text = _pick(f, (
                ("ipv4", f"{rng.choice(('192.0.2', '198.51.100', '203.0.113'))}.{rng.randint(1, 254)}"),
                ("ipv6", f"2001:db8::{rng.randint(1, 9999):x}"),
            ))  # fmt: skip
            return value_cls(text, E.WEB, fmt)
        case "device":
            fmt, text = _pick(f, (
                ("serial_prefixed", f"{_letters(f, 2)}-{rng.randint(2018, 2025)}-{_digits(f, 5)}"),
                ("serial_letters", f"{_letters(f, 3)}{_digits(f, 6)}{_letters(f, 1)}"),
                ("serial_digits", f"SN{_digits(f, 9)}"),
            ))  # fmt: skip
            return value_cls(text, E.DEVICE_ID, fmt)
        case "village" | "tehsil" | "district":
            return value_cls(rng.choice(lists[kind + "s"]), E.LOCATION, kind)
        case "postcode":
            return value_cls(_digits(f, 5), E.LOCATION, "postcode")
        case "occupation":
            return value_cls(rng.choice(lists["occupations"]), E.OCCUPATION, "occupation")
        case "employer":
            return value_cls(rng.choice(lists["employers"]), E.EMPLOYER, "employer")
        case "religion" | "sect" | "ethnicity":
            pool = {"religion": "religions", "sect": "sects", "ethnicity": "ethnicities"}[kind]
            return value_cls(rng.choice(lists[pool]), E.GROUP, kind)
        case "caste":
            return value_cls(rng.choice(lists["castes"]), E.GROUP, "caste")
    raise ValueError(f"unknown v2 slot {kind!r}")


SLOT_KINDS: frozenset[str] = frozenset({
    "passport", "nicop", "bform", "ntn", "licence", "iban", "account", "card", "wallet",
    "vehicle", "url", "ip", "device", "village", "tehsil", "district", "postcode",
    "occupation", "employer", "religion", "sect", "ethnicity", "caste",
})  # fmt: skip

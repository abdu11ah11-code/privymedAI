"""Redaction engine (Milestone 7): byte-for-byte preservation, modes, surrogates."""

from __future__ import annotations

import datetime as dt
import itertools
import re

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from privymed.redaction import MASK_CHAR, Mode, Redactor, merge_spans, redact
from privymed.redaction.surrogates import SurrogateGenerator
from privymed.schema import EntityType, Span

E = EntityType
LABELS = list(EntityType)


# ---------------------------------------------------------------- helpers
def check_invariants(text: str, spans: list[Span], result) -> None:  # type: ignore[no-untyped-def]
    """The engine's contract, checked from the outside."""
    out, reps = result.text, result.replacements
    merged, _ = merge_spans(spans)
    assert [(r.start, r.end) for r in reps] == [s.range for s in merged]
    assert [r.label for r in reps] == [s.label for s in merged]
    prev_end = prev_new_end = 0
    for r in reps:
        # every gap between spans is copied unchanged, in order
        assert out[prev_new_end : r.new_start] == text[prev_end : r.start]
        original, new = text[r.start : r.end], out[r.new_start : r.new_end]
        if result.mode is Mode.MASK:  # each character masked, line breaks kept
            assert new == "".join(c if c in "\n\r" else MASK_CHAR for c in original)
        elif r.method == "surrogate":  # a fake value, never the original
            assert new.casefold() != original.casefold()
        else:  # a bracketed label of the right type
            assert re.fullmatch(rf"\[{r.label.value}(_\d+)?\]", new)
        prev_end, prev_new_end = r.end, r.new_end
    assert out[prev_new_end:] == text[prev_end:]


@st.composite
def text_and_spans(draw: st.DrawFn) -> tuple[str, list[Span]]:
    alphabet = st.one_of(st.characters(), st.sampled_from("\n\r [] AaZ09-/.,@"))
    text = draw(st.text(alphabet=alphabet, min_size=1, max_size=80))
    n = draw(st.integers(0, 6))
    spans = []
    for _ in range(n):
        a = draw(st.integers(0, len(text) - 1))
        b = draw(st.integers(a + 1, len(text)))
        spans.append(Span(start=a, end=b, label=draw(st.sampled_from(LABELS))))
    return text, spans


# ---------------------------------------------------------------- properties
@settings(max_examples=400, deadline=None)
@given(data=text_and_spans(), mode=st.sampled_from(list(Mode)), indexed=st.booleans())
def test_non_pii_text_preserved_byte_for_byte(data, mode, indexed) -> None:  # type: ignore[no-untyped-def]
    text, spans = data
    result = Redactor(mode, indexed=indexed, seed=0).redact(text, spans)
    check_invariants(text, spans, result)


@settings(max_examples=200, deadline=None)
@given(data=text_and_spans())
def test_mask_keeps_length_and_line_breaks(data) -> None:  # type: ignore[no-untyped-def]
    text, spans = data
    out = redact(text, spans, Mode.MASK).text
    assert len(out) == len(text)
    merged, _ = merge_spans(spans)
    for s in merged:
        for i in range(s.start, s.end):
            assert out[i] == (text[i] if text[i] in "\n\r" else MASK_CHAR)


@settings(max_examples=200, deadline=None)
@given(spans=st.lists(st.tuples(st.integers(0, 50), st.integers(1, 20)), max_size=8))
def test_merge_is_union_of_ranges(spans) -> None:  # type: ignore[no-untyped-def]
    inp = [Span(start=a, end=a + n, label=E.ID) for a, n in spans]
    merged, absorbed = merge_spans(inp)
    covered_in = {i for s in inp for i in range(s.start, s.end)}
    covered_out = {i for s in merged for i in range(s.start, s.end)}
    assert covered_in == covered_out
    assert all(a.end <= b.start for a, b in itertools.pairwise(merged))
    assert absorbed == len(inp) - len(merged)


# ---------------------------------------------------------------- unit cases
NOTE = "Pt Ayesha Khan seen by Dr. Imran Malik. Khan, Ayesha agreed."


def _span(text: str, sub: str, label: E, nth: int = 0) -> Span:
    i = -1
    for _ in range(nth + 1):
        i = text.index(sub, i + 1)
    return Span(start=i, end=i + len(sub), label=label)


def test_label_mode_plain_and_indexed() -> None:
    spans = [
        _span(NOTE, "Ayesha Khan", E.PATIENT),
        _span(NOTE, "Imran Malik", E.STAFF),
        _span(NOTE, "Khan, Ayesha", E.PATIENT),
    ]
    assert redact(NOTE, spans).text == "Pt [PATIENT] seen by Dr. [STAFF]. [PATIENT] agreed."
    t = "Ayesha Khan and AYESHA  khan and Sara Ali"
    spans = [_span(t, "Ayesha Khan", E.PATIENT), _span(t, "AYESHA  khan", E.PATIENT),
             _span(t, "Sara Ali", E.PATIENT)]  # fmt: skip
    out = redact(t, spans, Mode.LABEL, indexed=True).text
    assert out == "[PATIENT_1] and [PATIENT_1] and [PATIENT_2]"


def test_overlapping_predictions_merge_to_union_with_longest_label() -> None:
    t = "Call 0300-1234567 now"
    spans = [Span(start=5, end=9, label=E.ID), Span(start=5, end=17, label=E.PHONE)]
    r = redact(t, spans)
    assert r.text == "Call [PHONE] now" and r.merged == 1


def test_adjacent_spans_are_not_merged() -> None:
    t = "AliKhan"
    spans = [Span(start=0, end=3, label=E.PATIENT), Span(start=3, end=7, label=E.STAFF)]
    assert redact(t, spans).text == "[PATIENT][STAFF]"


def test_rejects_out_of_bounds_and_bad_mask_char() -> None:
    with pytest.raises(ValueError):
        redact("abc", [Span(start=0, end=5, label=E.ID)])
    with pytest.raises(ValueError):
        Redactor(Mode.MASK, mask_char=" ")


def test_summary_has_no_text() -> None:
    spans = [_span(NOTE, "Ayesha Khan", E.PATIENT)]
    summary = redact(NOTE, spans, Mode.SURROGATE, seed=3).summary()
    assert "Ayesha" not in str(summary) and "Khan" not in str(summary)
    assert summary["replaced"] == 1


# ---------------------------------------------------------------- surrogates
def test_names_consistent_within_document_and_case_preserved() -> None:
    spans = [
        _span(NOTE, "Ayesha Khan", E.PATIENT),
        _span(NOTE, "Imran Malik", E.STAFF),
        _span(NOTE, "Khan, Ayesha", E.PATIENT),
    ]
    out = redact(NOTE, spans, Mode.SURROGATE, seed=5).text
    m = re.fullmatch(r"Pt (\w+) (\w+) seen by Dr\. (\w+) (\w+)\. (\w+), (\w+) agreed\.", out)
    assert m, out
    first, last, s_first, s_last, last2, first2 = m.groups()
    assert (last2, first2) == (last, first)
    assert {first, last}.isdisjoint({"Ayesha", "Khan"})
    assert len({first, last, s_first, s_last}) == 4  # no two people conflated
    g = SurrogateGenerator(seed=1)
    assert (g.surrogate(E.PATIENT, "AYESHA KHAN") or "").isupper()


def test_surrogates_differ_between_calls_without_seed() -> None:
    outs = {redact(NOTE, [_span(NOTE, "Ayesha Khan", E.PATIENT)], Mode.SURROGATE).text
            for _ in range(5)}  # fmt: skip
    assert len(outs) > 1


@pytest.mark.parametrize(
    "value",
    ["0300-1234567", "+92 300 1234567", "(042) 3576 1234", "35202-1234567-8", "3520212345678"],
)
def test_numbers_keep_format_and_change_digits(value: str) -> None:
    label = E.CNIC if value.startswith("352") else E.PHONE
    out = SurrogateGenerator(seed=2).surrogate(label, value)
    assert out is not None and out != value
    assert re.sub(r"\d", "9", out) == re.sub(r"\d", "9", value)
    if value.startswith("+92"):
        assert out.startswith("+92")


def test_same_number_in_two_formats_gets_one_surrogate_digit_string() -> None:
    g = SurrogateGenerator(seed=4)
    a, b = g.surrogate(E.PHONE, "0300-1234567"), g.surrogate(E.PHONE, "03001234567")
    assert a is not None and b is not None and a.replace("-", "") == b


def test_ids_keep_generic_prefixes_and_scramble_other_letters() -> None:
    g = SurrogateGenerator(seed=6)
    mrn = g.surrogate(E.ID, "MRN-2024-001234")
    assert mrn is not None and mrn.startswith("MRN-") and mrn != "MRN-2024-001234"
    code = g.surrogate(E.ID, "KQZ/24/00123")
    assert code is not None and not code.startswith("KQZ") and code[3:4] == "/"
    assert g.surrogate(E.ID, "ABC") is None  # nothing format-preserving: label fallback


def test_email_keeps_free_mail_domain_and_reuses_name_surrogates() -> None:
    g = SurrogateGenerator(seed=7)
    name = g.surrogate(E.PATIENT, "Ayesha Khan")
    email = g.surrogate(E.EMAIL, "ayesha.khan@gmail.com")
    assert email is not None and email.endswith("@gmail.com")
    assert name is not None
    first, last = name.lower().split()
    assert email.split("@")[0] == f"{first}.{last}"
    org = g.surrogate(E.EMAIL, "records@shifahealth.org.pk")
    assert org is not None and org.endswith(".org.pk") and "shifa" not in org


def test_dates_shift_consistently_and_keep_format() -> None:
    g = SurrogateGenerator(seed=8)
    pairs = {
        "05/03/1984": "%d/%m/%Y",
        "1984-03-05": "%Y-%m-%d",
        "5 March 1984": "%d %B %Y",
        "March 5, 1984": "%B %d, %Y",
        "05-Mar-1984": "%d-%b-%Y",
        "05.03.84": "%d.%m.%y",
    }
    shifts = set()
    for value, fmt in pairs.items():
        out = g.surrogate(E.DATE, value)
        assert out is not None and out != value
        orig = dt.datetime.strptime(value, fmt).date()
        new = dt.datetime.strptime(out, fmt.replace("%d", "%d")).date()
        shifts.add((new - orig).days)
    assert len(shifts) == 1 and 30 <= abs(shifts.pop()) <= 365


def test_partial_and_ordinal_dates() -> None:
    g = SurrogateGenerator(seed=9)
    assert re.fullmatch(r"[A-Z][a-z]{2} \d{1,2}", g.surrogate(E.DATE, "Mar 19") or "")
    assert re.fullmatch(r"[A-Z][a-z]+ \d{4}", g.surrogate(E.DATE, "March 2024") or "")
    assert re.fullmatch(
        r"\d{1,2}(st|nd|rd|th) [A-Z][a-z]+ \d{4}", g.surrogate(E.DATE, "2nd March 2024") or ""
    )
    assert g.surrogate(E.DATE, "29/02/2024") is not None  # leap day parses


@pytest.mark.parametrize("value", ["sometime last spring", "31/02/2024", "Mar Apr 2024"])
def test_unparseable_dates_fall_back_to_label(value: str) -> None:
    t = f"seen {value} ok"
    r = redact(t, [_span(t, value, E.DATE)], Mode.SURROGATE, seed=1)
    assert r.text == "seen [DATE] ok"
    assert r.replacements[0].method == "label_fallback"


def test_hospital_and_address_surrogates_are_new_values() -> None:
    g = SurrogateGenerator(seed=10)
    h = g.surrogate(E.HOSPITAL, "Shifa International Hospital")
    assert h and h != "Shifa International Hospital"
    assert g.surrogate(E.HOSPITAL, "shifa  international hospital") == h  # consistent
    a = g.surrogate(E.ADDRESS, "House No. 12, Street 4, F-7, Islamabad")
    assert a and a != "House No. 12, Street 4, F-7, Islamabad"


def test_surrogates_never_recreate_another_real_name_in_the_document() -> None:
    # Review of the dev check: shared surnames ("Farooqi" for patient and doctor) let a
    # surrogate for one person re-create another real name. The avoid list prevents it.
    t = "Pt Sana Farooqi, Dr. Bilal Farooqi, Dr. Omar Abbasi, Evergreen Surgical Hospital"
    spans = [
        _span(t, "Sana Farooqi", E.PATIENT),
        _span(t, "Bilal Farooqi", E.STAFF),
        _span(t, "Omar Abbasi", E.STAFF),
        _span(t, "Evergreen Surgical Hospital", E.HOSPITAL),
    ]
    real_words = {"sana", "farooqi", "bilal", "omar", "abbasi"}
    for seed in range(200):
        out = redact(t, spans, Mode.SURROGATE, seed=seed).text
        words = {w.casefold() for w in re.findall(r"[A-Za-z]+", out)}
        assert not words & real_words, (seed, out)
        assert "evergreen surgical hospital" not in out.casefold()


def test_cli_label_mode(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    from privymed.redaction.cli import main

    src = tmp_path / "note.txt"
    src.write_text("Call 0300-1234567 or mail a.b@example.com today.\n", encoding="utf-8")
    dst = tmp_path / "out.txt"
    main(["--system", "regex", "--input", str(src), "--output", str(dst)])
    assert dst.read_text(encoding="utf-8") == "Call [PHONE] or mail [EMAIL] today.\n"
    assert "0300" not in capsys.readouterr().err  # nothing but counts on stderr

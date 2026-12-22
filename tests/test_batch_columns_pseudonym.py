"""Column-aware tables and keyed pseudonyms in privymed-batch (PKLI Phase 1).

Regex system only, hand-written synthetic values."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import pytest

from privymed import batch
from privymed.batch_columns import cell_span, decide, header_label
from privymed.redaction.pseudonym import code, load_key, pseudonymise
from privymed.schema import EntityType, Span

KEY = b"synthetic-test-key-0123456789"


# ------------------------------------------------------------------ column policy
def test_header_words_pick_identifier_columns() -> None:
    assert header_label("Patient Name") is EntityType.PATIENT
    assert header_label("patient_id") is EntityType.ID
    assert header_label("CNIC") is EntityType.CNIC
    assert header_label("mobile_no") is EntityType.PHONE
    assert header_label("Date of Birth") is EntityType.DATE
    assert header_label("ward_code") is None and header_label("row_id") is None


def test_auto_policy_uses_header_then_sampled_length() -> None:
    names = ["row_id", "patient_name", "note", "hb", "flag"]
    rows = [["1", "Amina Khan", "Seen today, stable, review in two weeks.", "11.2", "Y"]] * 3
    assert decide(names, rows) == {
        "row_id": "keep",
        "patient_name": "cell:PATIENT",
        "note": "text",
        "hb": "keep",
        "flag": "keep",
    }


def test_auto_policy_fails_safe_on_unknown_columns() -> None:
    assert header_label("PatientName") is EntityType.PATIENT  # camelCase
    assert header_label("fullname") is EntityType.PATIENT  # "name" inside a word
    assert header_label("Village") is EntityType.LOCATION
    names = ["remarks", "codes", "flags", "amount"]
    rows = [["called Mr Ahmed", "C12.3", "Y", "1,200"], ["ok", "E11.9", "", "15.5"]] * 3
    # short words in an unknown column go to the detector instead of being copied
    assert decide(names, rows) == {
        "remarks": "text",
        "codes": "keep",
        "flags": "keep",
        "amount": "keep",
    }


def test_long_cells_are_text_even_with_an_identifier_header() -> None:
    rows = [["Patient settled overnight, observations stable, family informed."]] * 3
    assert decide(["nurse_comment"], rows) == {"nurse_comment": "text"}
    assert decide(["nurse_name"], [["Sana Iqbal"]] * 3) == {"nurse_name": "cell:STAFF"}


def test_policy_file_overrides_and_checks_names(tmp_path: Path) -> None:
    policy = tmp_path / "p.yaml"
    policy.write_text("columns:\n  hb: cell:ID\n  note: keep\ndefault: keep\n", encoding="utf-8")
    names = ["patient_name", "note", "hb"]
    assert decide(names, [], policy_file=str(policy)) == {
        "patient_name": "keep",
        "note": "keep",
        "hb": "cell:ID",
    }
    policy.write_text("columns:\n  nope: text\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="not in the CSV header"):
        decide(names, [], policy_file=str(policy))
    policy.write_text("columns:\n  hb: wipe\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="unknown column action"):
        decide(names, [], policy_file=str(policy))


def test_cell_span_skips_whitespace() -> None:
    assert [s.key for s in cell_span("  Amina Khan ", EntityType.PATIENT)] == [(2, 12, "PATIENT")]
    assert cell_span("   ", EntityType.PATIENT) == []


def wide_csv(tmp_path: Path, n_cols: int = 300) -> Path:
    names = ["patient_name", "cnic", "clinical_note"] + [f"lab_{i}" for i in range(n_cols)]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(names)
    people = [("Amina Khan", "35202-1234567-1"), ("Bilal Ahmed", "61101-7654321-3")]
    for i in range(6):
        name, cnic = people[i % 2]
        note = f"Seen by the team on 03/02/2025, call 0300-555012{i} if worse."
        w.writerow([name, cnic, note] + [str(i * j % 97) for j in range(n_cols)])
    path = tmp_path / "wide.csv"
    path.write_bytes(buf.getvalue().encode("utf-8"))
    return path


def run(tmp_path: Path, src: Path, *extra: str) -> dict[str, object]:
    out = tmp_path / ("out" + src.suffix)
    argv = ["--input", str(src), "--output", str(out), "--system", "regex", "--chunk", "4"]
    return batch.run_job(batch.parser().parse_args([*argv, *extra]))


def test_auto_columns_on_a_wide_table(tmp_path: Path) -> None:
    report = run(tmp_path, wide_csv(tmp_path))
    rows = list(csv.reader(io.StringIO((tmp_path / "out.csv").read_text("utf-8"))))
    assert rows[1][0] == "[PATIENT]" and rows[1][1] == "[CNIC]"  # whole cells, no model
    assert "0300-5550120" not in rows[1][2] and "[PHONE]" in rows[1][2]
    assert rows[1][3:] == [str(0 * j % 97) for j in range(300)]  # lab values kept
    assert report["column_actions"] == {"cell": 2, "text": 1, "keep": 300}
    assert "Amina" not in json.dumps(report)


# ------------------------------------------------------------------ pseudonyms
def test_codes_are_keyed_consistent_and_label_specific() -> None:
    a = code(KEY, EntityType.PATIENT, "Amina  KHAN")
    assert a == code(KEY, EntityType.PATIENT, "amina khan")  # case and spacing ignored
    assert a != code(KEY, EntityType.STAFF, "amina khan")
    assert a != code(b"another-synthetic-key-000000", EntityType.PATIENT, "amina khan")
    assert a.startswith("[PATIENT_") and len(a) == len("[PATIENT_]") + 16


def test_pseudonymise_replaces_merged_spans() -> None:
    text = "Amina Khan called Amina Khan"
    spans = [
        Span(start=0, end=10, label=EntityType.PATIENT),
        Span(start=18, end=28, label=EntityType.PATIENT),
    ]
    out, counts = pseudonymise(text, spans, KEY)
    c = code(KEY, EntityType.PATIENT, "Amina Khan")
    assert out == f"{c} called {c}" and counts == {"PATIENT": 2}


def test_key_is_required_and_never_written(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PRIVYMED_PSEUDONYM_KEY", raising=False)
    with pytest.raises(SystemExit, match="key"):
        load_key()
    monkeypatch.setenv("PRIVYMED_PSEUDONYM_KEY", KEY.decode())
    src = wide_csv(tmp_path, n_cols=2)
    run(tmp_path, src, "--mode", "pseudonym")
    out = (tmp_path / "out.csv").read_text("utf-8")
    rows = list(csv.reader(io.StringIO(out)))
    assert rows[1][0] == rows[3][0] == code(KEY, EntityType.PATIENT, "Amina Khan")
    assert rows[2][0] == code(KEY, EntityType.PATIENT, "Bilal Ahmed") != rows[1][0]
    for path in tmp_path.iterdir():
        assert KEY not in path.read_bytes()


def test_same_codes_across_files_and_workers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRIVYMED_PSEUDONYM_KEY", KEY.decode())
    src = wide_csv(tmp_path, n_cols=2)
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    run(a, src, "--mode", "pseudonym")
    run(b, src, "--mode", "pseudonym", "--workers", "2")
    assert (a / "out.csv").read_bytes() == (b / "out.csv").read_bytes()

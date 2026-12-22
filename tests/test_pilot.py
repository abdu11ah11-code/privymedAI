"""privymed-pilot (PKLI P4, launch plan 3.8), on hand-written synthetic notes."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from privymed import pilot
from privymed.io import read_documents
from privymed.schema import OFF_BY_DEFAULT, Document, EntityType, Span

E = EntityType
NOTES = {
    "amina_khan_MRN-001.txt": "Pt Amina Khan, 47 years. Call 0300-5550123.",
    "b.txt": "Pt Bilal Ahmed, 52 years. Call 0321-5550999.",
    "c.txt": "Pt Zoya Malik, 61 years. Call 0333-5550111.",
    "d.txt": "Pt Omar Sheikh, 38 years. Call 0345-5550222.",
}


def marks(text: str) -> list[list[Any]]:
    """The right marks for a note above: name, age, phone."""
    name_end, phone = text.index(","), text.index("0")
    return [
        [3, name_end, "PATIENT"],
        [name_end + 2, name_end + 4, "AGE"],
        [phone, len(text) - 1, "PHONE"],
    ]


@pytest.fixture
def work(tmp_path: Path) -> Path:
    source = tmp_path / "notes"
    source.mkdir()
    for name, text in NOTES.items():
        (source / name).write_text(text, encoding="utf-8")
    (source / "copy.txt").write_text(NOTES["b.txt"], encoding="utf-8")
    result = pilot.import_notes(tmp_path / "work", source)
    assert result == {"notes": 4, "empty_or_duplicate_skipped": 1}
    return tmp_path / "work"


def annotate(work: Path, name: str, change: Callable[[int, list[Any]], list[Any]]) -> None:
    docs = read_documents(pilot._notes_path(work))
    store = pilot.Annotations(docs, pilot._annotations_path(work, name))
    for i, d in enumerate(docs):
        store.save(d.doc_id, change(i, marks(d.text)), 90)


def all_marks(_i: int, m: list[Any]) -> list[Any]:
    return m


def oracle(_system: str) -> pilot.Predict:
    """Finds every phone and name, but shifts names by one character."""

    def predict(texts: list[str]) -> list[list[Span]]:
        out = []
        for t in texts:
            (s, e, _), _, (ps, pe, _) = marks(t)
            out.append([Span(start=s + 1, end=e, label=E.PATIENT),
                        Span(start=ps, end=pe, label=E.PHONE)])  # fmt: skip
        return out

    return predict


def test_import_drops_file_names_which_can_identify(work: Path) -> None:
    stored = pilot._notes_path(work).read_text("utf-8")
    assert "MRN-001" not in stored and "note-0001" in stored
    with pytest.raises(SystemExit, match="already holds notes"):
        pilot.import_notes(work, work)


def test_import_names_the_position_not_the_file_of_a_bad_note(tmp_path: Path) -> None:
    (tmp_path / "amina.txt").write_bytes(b"\xff\xfe\x00caf\xe9")
    with pytest.raises(SystemExit) as stop:
        pilot.import_notes(tmp_path / "w", tmp_path)
    assert "file 1" in str(stop.value) and "amina" not in str(stop.value)


def test_agreement_counts_by_hand(work: Path) -> None:
    annotate(work, "a", all_marks)
    # b misses the phone on the first note and marks one name a character short on the second
    annotate(
        work,
        "b",
        lambda i, m: m[:2] if i == 0 else [[4, *m[0][1:]], *m[1:]] if i == 1 else m,
    )
    r = pilot.agreement(work, "a", "b")
    # a: 12 marks, b: 11, 10 identical -> 20/23
    assert r["notes"] == 4 and r["same_span_and_type_f1"] == round(20 / 23, 4)
    assert r["per_type"]["PHONE"] == {"a": 4, "b": 3, "same": 3, "f1": round(6 / 7, 4)}
    assert r["identifier_characters_f1"] < 1


def test_adjudication_asks_about_every_difference(work: Path) -> None:
    annotate(work, "a", all_marks)
    annotate(work, "b", lambda i, m: m[:2] if i == 0 else m)
    store = pilot.adjudication(work, "a", "b")
    views = [store.view(d) for d in store.docs]
    assert [len(v["flags"]) for v in views] == [1, 0, 0, 0]
    assert views[0]["flags"][0][2] == "PHONE" and len(views[0]["spans"]) == 2
    assert store.path.stem == pilot.FINAL


def test_split_needs_every_note_and_runs_once(work: Path) -> None:
    docs = read_documents(pilot._notes_path(work))
    store = pilot.Annotations(docs, pilot._annotations_path(work, "a"))
    store.save(docs[0].doc_id, [], 0)
    with pytest.raises(SystemExit, match="3 of 4 notes are not annotated"):
        pilot.split(work, "a")
    annotate(work, "a", all_marks)
    info = pilot.split(work, "a")
    ids = [{d.doc_id for d in read_documents(work / p / "gold.jsonl")} for p in pilot.PARTS]
    assert len(ids[0]) == len(ids[1]) == 2 and not ids[0] & ids[1]
    assert info["by_hand"] == {"a": {"notes": 2, "median_minutes": 1.5}}
    with pytest.raises(SystemExit, match="already split"):
        pilot.split(work, "a")


def test_heldout_is_guarded_and_measured_once(work: Path) -> None:
    annotate(work, "a", all_marks)
    pilot.split(work, "a")

    def run(final: bool = True) -> dict[str, Any]:
        return pilot.evaluate_part(work, "heldout", ["regex_v2"], final, predictor=oracle)

    with pytest.raises(SystemExit, match="--final"):
        run(final=False)
    gold = work / "heldout" / "gold.jsonl"
    original = gold.read_bytes()
    gold.write_bytes(original + b"\n")
    with pytest.raises(SystemExit, match="changed since the split"):
        run()
    gold.write_bytes(original)
    run()
    assert not (work / "heldout" / "errors.csv").exists()
    with pytest.raises(SystemExit, match="already been measured"):
        run()


def test_score_by_hand() -> None:
    text = "Pt Amina Khan, 47 years, stable."
    doc = Document(doc_id="n", text=text,
                   spans=(Span(start=3, end=13, label=E.PATIENT),
                          Span(start=15, end=17, label=E.AGE)))  # fmt: skip
    preds = [[Span(start=3, end=8, label=E.PATIENT),  # leaves " Khan" visible
              Span(start=15, end=17, label=E.AGE),  # detected but left visible on purpose
              Span(start=25, end=31, label=E.STAFF)]]  # "stable" is not an identifier  # fmt: skip
    r = pilot.score([doc], preds, OFF_BY_DEFAULT)
    assert (r["characters_visible"], r["identifier_characters"]) == (5, 10)
    assert (r["redacted_but_not_identifier"], r["redacted_characters"]) == (6, 11)
    assert r["names_missed_rate"] == 0.5 and "AGE" not in r["per_type"]
    assert r["per_type"]["PATIENT"]["partly_visible"] == 1
    assert r["meets_target"] == {"missed": False, "over_redaction": False}
    both = pilot.score([doc], preds, frozenset())
    assert (both["characters_visible"], both["identifier_characters"]) == (5, 12)


def test_nothing_to_measure_is_not_a_pass() -> None:
    r = pilot.score([Document(doc_id="n", text="No identifiers.")], [[]], OFF_BY_DEFAULT)
    assert r["missed_rate"] is None
    assert r["meets_target"] == {"missed": False, "over_redaction": False}


def test_reports_hold_no_note_text(work: Path) -> None:
    annotate(work, "a", all_marks)
    pilot.split(work, "a")
    pilot.evaluate_part(work, "dev", ["regex_v2"], predictor=oracle)
    written = "".join(
        (work / "dev" / f).read_text("utf-8") for f in ("report.json", "report.md", "errors.csv")
    )
    for text in NOTES.values():
        for word in (*text[3 : text.index(",")].split(), text[-13:-1]):
            assert word not in written
    assert "partly visible" in written and "NOT MEASURED" in written  # no assisted run yet


def test_real_rules_run_end_to_end(work: Path) -> None:
    annotate(work, "a", all_marks)
    pilot.split(work, "a")
    report = pilot.evaluate_part(work, "dev", ["regex_v2", "regex"])
    phones = report["systems"]["regex_v2"]["per_type"]["PHONE"]
    assert phones["characters_visible"] == 0 and set(report["systems"]) == {"regex_v2", "regex"}


def test_assisted_work_never_becomes_gold(work: Path) -> None:
    annotate(work, "a", all_marks)
    pilot.split(work, "a")
    docs = read_documents(work / "dev" / "gold.jsonl")
    path = pilot._annotations_path(work, "nida", assisted=True)
    store = pilot.Annotations(docs, path, assisted_by="hybrid")
    store.save(docs[0].doc_id, [], 30)
    with pytest.raises(SystemExit, match="no annotations by 'nida'"):
        pilot._load_annotations(work, "nida")
    with pytest.raises(SystemExit, match="another mode"):
        pilot.Annotations(docs, path)
    report = pilot.evaluate_part(work, "dev", ["regex_v2"], predictor=oracle)
    assert report["effort"]["with_privymed"] == {"nida": {"notes": 1, "median_minutes": 0.5}}


def test_page_serves_and_saves_without_leaking(work: Path) -> None:
    from fastapi.testclient import TestClient

    docs = read_documents(pilot._notes_path(work))
    path = pilot._annotations_path(work, "a")
    app = pilot.create_app(pilot.Annotations(docs, path), "t")
    client = TestClient(app, base_url="http://127.0.0.1")
    state = client.get("/api/state").json()
    assert state["labels"] == [t.value for t in EntityType] and state["done"] == []
    note = client.get("/api/note/note-0001").json()
    assert note["spans"] == [] and note["flags"] == []  # an unmarked note
    body = {"spans": marks(note["text"]), "seconds": 12}
    assert client.post("/api/note/note-0001", json=body).json()["done"] == ["note-0001"]
    bad = client.post("/api/note/note-0002", json={"spans": [[2, 5, "PATIENT"]]})
    assert bad.status_code == 422 and bad.json() == {"detail": "not saved: ValidationError"}
    for word in note["text"].split()[1:3]:  # offsets and labels only on disk
        assert word not in path.read_text("utf-8")
    assert "pilot" in client.get("/").text or "Mark identifiers" in client.get("/").text
    rebound = TestClient(app, base_url="http://evil.example")
    assert rebound.get("/api/note/note-0001").status_code == 400


def test_annotator_names_cannot_escape_the_folder(work: Path) -> None:
    with pytest.raises(SystemExit, match="annotator names"):
        pilot._annotations_path(work, "../x")


def test_errors_do_not_quote_the_note(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = tmp_path / "n.jsonl"
    source.write_text('{"text": "Amina Khan"', encoding="utf-8")
    with pytest.raises(SystemExit) as stop:
        pilot.main(["import", "--work", str(tmp_path / "w"), "--notes", str(source)])
    assert "Amina" not in json.dumps(str(stop.value))

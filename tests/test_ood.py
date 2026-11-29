"""Test-OOD generation and review (Milestone 2b). No LLM calls: generation logic is tested
with fixed texts; the review store, flags, agreement and freeze run on a temporary root."""

from __future__ import annotations

import datetime as dt
import json
import random
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from privymed.data_generation import ood, ood_review
from privymed.data_generation.entities import EntityFactory
from privymed.io import read_documents, write_documents
from privymed.schema import Document, EntityType, Span

E = EntityType


# ------------------------------------------------------------------ generation
def _shape(text: str) -> str:
    return re.sub(r"[A-Za-z]", "a", re.sub(r"\d", "9", text))


def test_ood_formats_are_new_shapes_for_every_type() -> None:
    """Review M2b-M7: OOD values must not share a character shape with any v1 value."""
    factory, rng = EntityFactory(seed=1), random.Random(1)
    v1: dict[EntityType, set[str]] = {t: set() for t in (E.PHONE, E.CNIC, E.ID, E.DATE, E.ADDRESS)}
    for _ in range(3000):
        v1[E.PHONE].add(_shape(factory.phone().text))
        v1[E.CNIC].add(_shape(factory.cnic().text))
        v1[E.ID].add(_shape(factory.record_id().text))
        v1[E.DATE].add(_shape(factory.date().text))
        v1[E.ADDRESS].add(_shape(factory.address().text))
    for _ in range(300):
        assert _shape(ood.ood_phone(rng)[1]) not in v1[E.PHONE]
        assert _shape(ood.ood_cnic(rng)[1]) not in v1[E.CNIC]
        assert _shape(ood.ood_record_id(rng)[1]) not in v1[E.ID]
        assert _shape(ood.ood_date(dt.date(2024, 1, 3), rng)[1]) not in v1[E.DATE]
        assert _shape(ood.ood_address(rng)[1]) not in v1[E.ADDRESS]


def test_draw_values_deterministic_distinct_and_unambiguous() -> None:
    def draw(seed: int) -> list[ood.Planted]:
        return ood.draw_values(EntityFactory(seed=seed), random.Random(seed), 0.5)

    assert draw(5) == draw(5)
    for seed in range(60):
        values = draw(seed)
        assert not ood.ambiguous(values)
        texts = [p.text.casefold() for p in values]
        assert len(texts) == len(set(texts))
        assert values[0].label is E.PATIENT and any(p.label is E.STAFF for p in values)
    assert any(p.fmt.startswith("ood_") for s in range(20) for p in draw(s))


def test_ambiguous_detects_shared_name_words_and_nesting() -> None:
    P = ood.Planted  # noqa: N806
    shared = [P(E.PATIENT, "Ayesha Khan", "full", "p"), P(E.STAFF, "Imran Khan", "full", "s")]
    assert ood.ambiguous(shared)
    nested = [
        P(E.STAFF, "Malik", "last_only", "s"),
        P(E.HOSPITAL, "Malik Memorial Hospital", "full", "h"),
    ]
    assert ood.ambiguous(nested)
    fine = [P(E.PATIENT, "Ayesha Khan", "full", "p"), P(E.EMAIL, "ayesha.khan@gmail.com", "x", "e")]
    assert not ood.ambiguous(fine)


def test_locate_finds_whole_token_occurrences_and_prefers_longer() -> None:
    planted = [
        ood.Planted(E.PATIENT, "Ayesha Khan", "full", "patient name"),
        ood.Planted(E.EMAIL, "ayesha.khan@gmail.com", "x", "email"),
        ood.Planted(E.STAFF, "Juliet O.", "ood_first_initial", "clinician"),
    ]
    text = "Ayesha Khan (ayesha.khan@gmail.com) saw Juliet O. today. Ayesha Khanum is someone else."
    spans = ood.locate(text, planted)
    assert spans is not None
    assert [text[s.start : s.end] for s in spans] == [
        "Ayesha Khan",
        "ayesha.khan@gmail.com",
        "Juliet O.",
    ]
    assert ood.locate("no values here", planted) is None


def test_acceptable_and_clean_output() -> None:
    assert ood.clean_output("```\nhello world\n```") == "hello world"
    assert not ood.acceptable("too short")
    assert not ood.acceptable("**bold** " + "word " * 100)
    assert ood.acceptable("word " * 100)


def test_prompt_lists_every_value_verbatim() -> None:
    planted = [ood.Planted(E.DATE, "3rd of January, 2024", "ood_ordinal_of", "date")]
    msgs = ood.build_prompt("voice_memo", planted)
    assert '"3rd of January, 2024"' in msgs[1]["content"]
    assert "copied exactly" in msgs[1]["content"]


# ------------------------------------------------------------------ flags
TEXT = (
    "Pt Ayesha Khan seen by Dr. Imran Malik on 3rd of January, 2024. Mrs. Khan called 0300-1234567."
)
PLANTED = (
    (3, 14, E.PATIENT, "full"),
    (27, 38, E.STAFF, "full"),
    (42, 62, E.DATE, "ood_ordinal_of"),
)


def _doc(
    i: int, text: str = TEXT, planted: tuple[tuple[int, int, EntityType, str], ...] = PLANTED
) -> Document:
    spans = tuple(Span(start=s, end=e, label=lab, fmt=f) for s, e, lab, f in planted)
    return Document(
        doc_id=f"ood_v1_{i:04d}", text=text, spans=spans, metadata={"style": "operation"}
    )


def _found(
    doc: Document, systems: dict[str, list[Span]] | None = None
) -> set[tuple[str, str, str]]:
    flags = ood_review.candidate_flags(doc, systems or {})
    return {(doc.text[f["start"] : f["end"]], f["label"], f["kind"]) for f in flags}


def test_add_flags_for_unplanted_pii() -> None:
    found = _found(_doc(0))
    assert ("Khan", "PATIENT", "add") in found  # planted name word re-used ("Mrs. Khan")
    assert ("0300-1234567", "PHONE", "add") in found
    assert not any(f[0] == "Ayesha Khan" for f in found)  # inside gold: no flag


def test_boundary_flags_for_truncated_gold() -> None:
    """Review M2b-I2: a planted "March 2024" inside "15 March 2024" must be surfaced."""
    text = "Admitted on 15 March 2024 under Dr. Sara Ali Niazi."
    doc = _doc(1, text, ((15, 25, E.DATE, "x"), (36, 44, E.STAFF, "x")))
    found = _found(doc)
    assert ("15 March 2024", "DATE", "boundary") in found
    assert ("Sara Ali Niazi", "STAFF", "boundary") in found


def test_no_merging_across_labels() -> None:
    """Review M2b-I5: a date next to a phone stays two flags."""
    text = "Planted Sana Ali. Visit 12-03-2024 0300 1234567 ok."
    doc = _doc(2, text, ((8, 16, E.PATIENT, "x"),))
    flags = ood_review.candidate_flags(doc, {})
    labels = {(text[f["start"] : f["end"]], f["label"]) for f in flags}
    assert ("12-03-2024", "DATE") in labels
    assert not any(f["label"] == "PHONE" and "2024" in text[f["start"] : f["end"]] for f in flags)


def test_trim_keeps_initial_full_stop_and_skips_medical_codes() -> None:
    text = "Seen by Juliet O. for COVID-19; BP 120/80."
    assert ood_review._trim(text, 8, 18) == (8, 17)  # "Juliet O."
    doc = _doc(3, text, ((8, 17, E.STAFF, "x"),))
    assert not any(f[0] in ("COVID-19", "120/80") for f in _found(doc))


def test_flags_from_every_system_are_kept_with_reasons() -> None:
    systems = {
        "presidio": [Span(start=82, end=94, label=E.PHONE)],
        "llm": [Span(start=69, end=73, label=E.PATIENT)],
    }
    flags = ood_review.candidate_flags(_doc(4), systems)
    phone = next(f for f in flags if f["label"] == "PHONE")
    assert {"presidio", "pattern"} <= set(phone["reasons"])
    assert all(f["id"] == ood_review.flag_id(f) for f in flags)


# ------------------------------------------------------------------ review store
@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / ".git").mkdir()
    write_documents(tmp_path / ood_review.DRAFT, [_doc(i) for i in range(30)])
    record = {"prompt_version": "v", "model": "m", "model_digest": "d", "config": {"seed": 1}}
    (tmp_path / ood_review.DRAFT).with_suffix(".record.json").write_text(json.dumps(record))
    flags = [
        {"doc_id": f"ood_v1_{i:04d}", "flags": ood_review.candidate_flags(_doc(i), {})}
        for i in range(30)
    ]
    (tmp_path / ood_review.FLAGS).write_text("\n".join(json.dumps(f) for f in flags) + "\n")
    return tmp_path


def _decide_all(store: ood_review.ReviewStore, doc_id: str) -> dict[str, str]:
    return {
        f["id"]: "accepted" if f["kind"] == "add" else "dismissed" for f in store.flags_for(doc_id)
    }


FULL: list[list[Any]] = [
    [3, 14, "PATIENT"],
    [27, 38, "STAFF"],
    [42, 62, "DATE"],
    [69, 73, "PATIENT"],
    [81, 93, "PHONE"],
]


def test_full_spans_match_the_text() -> None:
    assert [TEXT[int(s) : int(e)] for s, e, _ in FULL] == [
        "Ayesha Khan", "Imran Malik", "3rd of January, 2024", "Khan", "0300-1234567",
    ]  # fmt: skip


def test_blind_sample_is_deterministic(root: Path) -> None:
    store = ood_review.ReviewStore(root)
    assert store.blind == ood_review.blind_ids(store.order)
    assert len(store.blind) == ood_review.BLIND_N


def test_store_validates_spans_and_flag_decisions(root: Path) -> None:
    store = ood_review.ReviewStore(root)
    doc_id = next(k for k in store.order if k not in store.blind)
    ok = _decide_all(store, doc_id)
    with pytest.raises(ValueError):  # overlapping spans
        store.save(doc_id, {"status": "accepted", "flag_decisions": ok,
                            "spans": [[3, 14, "PATIENT"], [10, 20, "STAFF"]]})  # fmt: skip
    with pytest.raises(ValueError, match="every flag"):  # review M2b-M3: undecided flags
        store.save(doc_id, {"status": "accepted", "spans": FULL, "flag_decisions": {}})
    with pytest.raises(ValueError, match="every flag"):  # bogus decision value
        bogus = {k: "maybe" for k in ok}
        store.save(doc_id, {"status": "accepted", "spans": FULL, "flag_decisions": bogus})
    store.save(doc_id, {"status": "accepted", "spans": FULL, "flag_decisions": ok, "seconds": 5})
    again = ood_review.ReviewStore(root)
    assert again.records[doc_id]["spans"] == FULL
    assert again.records[doc_id]["draft_sha256"] == again.draft_sha
    assert again.status()["reviewed"] == 1
    store.save(store.order[-1], {"status": "rejected", "reason": "unusable"})  # no decisions


def test_blind_spans_become_flags_for_adjudication(root: Path) -> None:
    store = ood_review.ReviewStore(root)
    k = store.blind[0]
    store.save(k, {"blind_spans": [[3, 14, "PATIENT"], [81, 93, "PHONE"], [42, 50, "DATE"]]})
    blind = {
        (f["start"], f["end"], f["kind"])
        for f in store.flags_for(k)
        if "blind pass" in f["reasons"]
    }
    assert (81, 93, "add") in blind and (42, 50, "boundary") in blind
    assert not any(s == 3 for s, _, _ in blind)  # identical to planted: no flag


def _complete(store: ood_review.ReviewStore) -> None:
    for k in store.order:
        if k in store.blind:  # the blind pass found the phone and missed the date
            blind = [[3, 14, "PATIENT"], [27, 38, "STAFF"], [69, 73, "PATIENT"], [81, 93, "PHONE"]]
            store.save(k, {"blind_spans": blind})
        if k == store.order[-1]:
            store.save(k, {"status": "rejected", "reason": "test"})
        else:
            decisions = _decide_all(store, k)
            store.save(k, {"status": "accepted", "spans": FULL, "flag_decisions": decisions})


def test_freeze_preconditions_and_outputs(root: Path) -> None:
    store = ood_review.ReviewStore(root)
    with pytest.raises(SystemExit, match="not finished"):
        ood_review.freeze(root, allow_dirty=True)
    _complete(store)
    with pytest.raises(SystemExit, match="uncommitted"):  # temp root is not a clean repo
        ood_review.freeze(root)
    out = ood_review.freeze(root, allow_dirty=True)
    assert out["docs"] == 29
    manifest = json.loads((root / ood_review.MANIFEST).read_text())
    assert manifest["files"]["test_ood"]["docs"] == 29
    assert manifest["files"]["ood_draft"]["sha256"] == store.draft_sha
    assert manifest["review_sha256"] and manifest["flags_sha256"]
    final = read_documents(root / ood_review.FINAL)
    assert {s.fmt for s in final[0].spans} == {"full", "ood_ordinal_of", "review_added"}
    blind = out["report"]["blind_pass"]
    assert blind["strict_vs_final"]["recall"] == 0.8
    assert blind["strict_vs_final"]["precision"] == 1.0
    with pytest.raises(SystemExit, match="already frozen"):  # review M2b-M4
        ood_review.freeze(root, allow_dirty=True)


def test_freeze_refuses_review_made_on_another_draft(root: Path) -> None:
    _complete(ood_review.ReviewStore(root))
    write_documents(root / ood_review.DRAFT, [_doc(i) for i in range(31)])
    with pytest.raises(SystemExit, match="different draft"):
        ood_review.freeze(root, allow_dirty=True)


def test_evaluator_refuses_test_ood_until_final(root: Path) -> None:
    """Review M2b-M5: the frozen set and the drafts are guarded; --final runs."""
    from privymed.evaluation.runner import _protected_test_hashes, evaluate_system

    _complete(ood_review.ReviewStore(root))
    ood_review.freeze(root, allow_dirty=True)
    manifest = root / ood_review.MANIFEST
    files = json.loads(manifest.read_text())["files"]
    hashes = _protected_test_hashes(root)
    assert files["test_ood"]["sha256"] in hashes and files["ood_draft"]["sha256"] in hashes
    with pytest.raises(PermissionError):
        evaluate_system("regex", "test_ood", manifest, root)
    report = evaluate_system("regex", "test_ood", manifest, root, final=True)
    assert report["metrics"]["n_docs"] == 29  # type: ignore[index]


def test_backup_copies_review_work(root: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    store = ood_review.ReviewStore(root)
    store.save(store.order[-1], {"status": "rejected", "reason": "x"})
    dest = ood_review.backup(root, tmp_path_factory.mktemp("bk"))
    assert (dest / "review.jsonl").is_file() and (dest / "BACKUP_SHA256.txt").is_file()


def test_review_api(root: Path) -> None:
    from fastapi.testclient import TestClient

    client = TestClient(ood_review.create_app(root))
    st = client.get("/api/state").json()
    assert len(st["order"]) == 30 and len(st["blind"]) == ood_review.BLIND_N
    k = next(x for x in st["order"] if x not in st["blind"])
    doc = client.get(f"/api/doc/{k}").json()
    assert doc["planted"][0] == [3, 14, "PATIENT"] and all("id" in f for f in doc["flags"])
    bad = client.post(f"/api/doc/{k}", json={"status": "accepted", "spans": [[0, 999, "ID"]]})
    assert bad.status_code == 422
    undecided = client.post(f"/api/doc/{k}", json={"status": "accepted", "spans": doc["planted"]})
    assert undecided.status_code == 422 and "flag" in undecided.json()["detail"]
    decisions = {f["id"]: "dismissed" for f in doc["flags"]}
    body = {"status": "accepted", "spans": doc["planted"], "flag_decisions": decisions}
    ok = client.post(f"/api/doc/{k}", json=body)
    assert ok.status_code == 200 and ok.json()["status"]["reviewed"] == 1
    assert "Test-OOD review" in client.get("/").text
    assert "buildSegments" in client.get("/review_core.mjs").text


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_review_ui_core_logic_under_node() -> None:
    from privymed.config import find_repo_root

    res = subprocess.run(
        ["node", "--test", "tests/js"], cwd=find_repo_root(), capture_output=True, text=True
    )
    assert res.returncode == 0, res.stdout + res.stderr

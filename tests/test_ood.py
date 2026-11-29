"""Test-OOD generation and review (Milestone 2b). No LLM calls: generation logic is tested
with fixed texts; the review store, flags, agreement and freeze run on a temporary root."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from privymed.data_generation import ood, ood_review
from privymed.data_generation.entities import EntityFactory
from privymed.io import read_documents, write_documents
from privymed.schema import Document, EntityType, Span

E = EntityType


def test_ood_formats_are_not_v1_formats() -> None:
    from privymed.data_generation.entities import DATE_FORMATS

    rng = random.Random(0)
    import datetime as dt

    fmts = {ood.ood_date(dt.date(2024, 1, 3), rng)[0] for _ in range(200)}
    assert fmts and all(f.startswith("ood_") and f not in DATE_FORMATS for f in fmts)


def test_draw_values_deterministic_distinct_and_typed() -> None:
    def draw(seed: int) -> list[ood.Planted]:
        return ood.draw_values(EntityFactory(seed=seed), random.Random(seed), 0.5)

    a, b = draw(5), draw(5)
    assert a == b
    texts = [p.text.casefold() for p in a]
    assert len(texts) == len(set(texts))
    assert a[0].label is E.PATIENT and any(p.label is E.STAFF for p in a)
    assert any(p.fmt.startswith("ood_") for s in range(20) for p in draw(s))


def test_locate_finds_all_whole_token_occurrences_and_prefers_longer() -> None:
    planted = [
        ood.Planted(E.PATIENT, "Ayesha Khan", "full", "patient name"),
        ood.Planted(E.EMAIL, "ayesha.khan@gmail.com", "x", "email"),
        ood.Planted(E.PHONE, "0300-1234567", "x", "phone"),
    ]
    text = "Ayesha Khan (ayesha.khan@gmail.com) called 0300-1234567. Ayesha Khanum is someone else."
    spans = ood.locate(text, planted)
    assert spans is not None
    got = [(text[s.start : s.end], s.label) for s in spans]
    assert got == [
        ("Ayesha Khan", E.PATIENT),
        ("ayesha.khan@gmail.com", E.EMAIL),
        ("0300-1234567", E.PHONE),
    ]  # "Khanum" is not a whole-token match; the name inside the email is dropped
    assert ood.locate("no values here", planted) is None


def test_acceptable_and_clean_output() -> None:
    assert ood.clean_output("```\nhello world\n```") == "hello world"
    assert not ood.acceptable("too short")
    assert not ood.acceptable("**bold** " + "word " * 100)
    assert ood.acceptable("word " * 100)


def test_prompt_lists_every_value_verbatim() -> None:
    planted = [ood.Planted(E.DATE, "3rd of January, 2024", "ood_ordinal_of", "date")]
    msgs = ood.build_prompt("operation", planted)
    assert '"3rd of January, 2024"' in msgs[1]["content"]
    assert ood.STYLES["operation"] in msgs[1]["content"]


# ------------------------------------------------------------------ review
TEXT = (
    "Pt Ayesha Khan seen by Dr. Imran Malik on 3rd of January, 2024. Mrs. Khan called 0300-1234567."
)


def _doc(i: int) -> Document:
    spans = (
        Span(start=3, end=14, label=E.PATIENT, fmt="full"),
        Span(start=27, end=38, label=E.STAFF, fmt="full"),
        Span(start=42, end=62, label=E.DATE, fmt="ood_ordinal_of"),
    )
    return Document(
        doc_id=f"ood_v1_{i:04d}", text=TEXT, spans=spans, metadata={"style": "operation"}
    )


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / ".git").mkdir()
    docs = [_doc(i) for i in range(30)]
    write_documents(tmp_path / ood_review.DRAFT, docs)
    record = {"prompt_version": "v", "model": "m", "model_digest": "d", "config": {"seed": 1}}
    (tmp_path / ood_review.DRAFT).with_suffix(".record.json").write_text(json.dumps(record))
    (tmp_path / "data/manifests").mkdir(parents=True)
    return tmp_path


def test_candidate_flags_find_unplanted_pii() -> None:
    flags = ood_review.candidate_flags(_doc(0), {"regex": []})
    found = {(TEXT[f["start"] : f["end"]], f["label"]) for f in flags}
    assert ("Khan", "PATIENT") in found  # word of a planted name used again ("Mrs. Khan")
    assert ("0300-1234567", "PHONE") in found  # pattern
    assert not any(f["start"] < 14 and f["end"] > 3 for f in flags)  # never overlaps gold


def test_blind_sample_is_deterministic(root: Path) -> None:
    store = ood_review.ReviewStore(root)
    assert store.blind == ood_review.blind_ids(store.order)
    assert len(store.blind) == ood_review.BLIND_N


def test_store_validates_and_persists(root: Path) -> None:
    store = ood_review.ReviewStore(root)
    doc_id = store.order[0]
    with pytest.raises(ValueError):  # overlapping spans
        store.save(doc_id, {"status": "accepted", "spans": [[3, 14, "PATIENT"], [10, 20, "STAFF"]]})
    with pytest.raises(ValueError):  # leading whitespace
        store.save(doc_id, {"status": "accepted", "spans": [[2, 14, "PATIENT"]]})
    store.save(doc_id, {"status": "accepted", "spans": [[3, 14, "PATIENT"]], "seconds": 5})
    again = ood_review.ReviewStore(root)
    assert again.records[doc_id]["spans"] == [[3, 14, "PATIENT"]]
    assert again.status()["reviewed"] == 1


def test_freeze_requires_complete_review_then_writes_manifest(root: Path) -> None:
    store = ood_review.ReviewStore(root)
    with pytest.raises(SystemExit):
        ood_review.freeze(root)
    full = [[3, 14, "PATIENT"], [27, 38, "STAFF"], [42, 62, "DATE"], [69, 73, "PATIENT"]]
    for k in store.order:
        if k in store.blind:  # the blind reviewer missed the date
            store.save(
                k, {"blind_spans": [[3, 14, "PATIENT"], [27, 38, "STAFF"], [69, 73, "PATIENT"]]}
            )
        status = "rejected" if k == store.order[-1] else "accepted"
        store.save(k, {"status": status, "spans": full, "reason": "test"})
    out = ood_review.freeze(root)
    assert out["docs"] == 29
    manifest = json.loads((root / ood_review.MANIFEST).read_text())
    assert manifest["files"]["test_ood"]["docs"] == 29
    final = read_documents(root / ood_review.FINAL)
    assert {s.fmt for s in final[0].spans} == {"full", "ood_ordinal_of", "review_added"}
    report = out["report"]
    assert report["spans_added_in_review"] == 29 and report["planted_removed"] == 0
    blind = report["blind_sample"]
    assert (
        blind["strict_vs_final"]["recall"] == 0.75 and blind["strict_vs_final"]["precision"] == 1.0
    )
    assert blind["gold_chars_found_blind"] < blind["gold_chars"]


def test_frozen_ood_file_is_guarded_by_the_evaluator(root: Path) -> None:
    from privymed.evaluation.runner import _protected_test_hashes

    store = ood_review.ReviewStore(root)
    for k in store.order:
        if k in store.blind:
            store.save(k, {"blind_spans": []})
        store.save(k, {"status": "accepted", "spans": [[3, 14, "PATIENT"]]})
    ood_review.freeze(root)
    manifest = json.loads((root / ood_review.MANIFEST).read_text())
    assert manifest["files"]["test_ood"]["sha256"] in _protected_test_hashes(root)


def test_review_api(root: Path) -> None:
    from fastapi.testclient import TestClient

    client = TestClient(ood_review.create_app(root))
    st = client.get("/api/state").json()
    assert len(st["order"]) == 30 and len(st["blind"]) == ood_review.BLIND_N
    doc = client.get(f"/api/doc/{st['order'][0]}").json()
    assert doc["planted"][0] == [3, 14, "PATIENT"]
    bad = client.post(
        f"/api/doc/{st['order'][0]}", json={"status": "accepted", "spans": [[0, 999, "ID"]]}
    )
    assert bad.status_code == 422
    ok = client.post(
        f"/api/doc/{st['order'][0]}", json={"status": "accepted", "spans": doc["planted"]}
    )
    assert ok.status_code == 200 and ok.json()["status"]["reviewed"] == 1
    assert "Test-OOD review" in client.get("/").text

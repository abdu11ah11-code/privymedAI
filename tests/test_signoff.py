"""Reviewer sign-off and release certificate (launch plan 3.3)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from privymed import batch, docs_cli, signoff
from privymed.redaction.pseudonym import KEY_ENV
from privymed.signoff import Review, create_app, digest, records, upper_limit, verify

MISSED = "zarina-left-visible"


def job(tmp_path: Path, name: str = "out.csv", rows: int = 12, *extra: str) -> Path:
    src, out = tmp_path / "in.csv", tmp_path / name
    lines = [f"{i % 3},Pt Ayesha Khan seen on 05/03/2024 {MISSED}" for i in range(rows)]
    src.write_text("mrn,note\n" + "\n".join(lines) + "\n", "utf-8")
    argv = ["--input", str(src), "--output", str(out), "--system", "regex_v2", *extra]
    batch.run_job(batch.parser().parse_args(argv))
    return out


def finish(review: Review, findings: int = 0) -> dict[str, Any]:
    for n, index in enumerate(review.state["sample"]):
        review.answer(index, ["PATIENT"] if n < findings else [])
    return review.sign()


def test_certificate_holds_the_facts_and_no_text(tmp_path: Path) -> None:
    out = job(tmp_path)
    cert = finish(Review(out, "A. Reviewer", sample=5))
    assert cert["decision"] == "APPROVED" and cert["reviewer"] == "A. Reviewer"
    assert cert["output"] == {"kind": "csv", "sha256": digest(out), "records": 12}
    assert cert["job"]["model_version"] == "2.0" and cert["job"]["mode"] == "label"
    assert cert["check"]["records_checked"] == 5
    saved = "".join(p.read_text("utf-8") for p in tmp_path.glob("out.csv.*"))
    assert "NOT a" not in saved and "not a legal or regulatory" in saved
    assert MISSED not in saved and "[PATIENT]" not in saved


def test_limit_is_fixed_before_the_review(tmp_path: Path) -> None:
    out = job(tmp_path)
    assert finish(Review(out, "A. Reviewer", sample=5), findings=1)["decision"] == "NOT APPROVED"
    for p in (*tmp_path.glob("out.csv.review*"), *tmp_path.glob("out.csv.cert*")):
        p.unlink()
    Review(out, "A. Reviewer", sample=5, accept=1)
    with pytest.raises(SystemExit, match="fixed"):
        Review(out, "A. Reviewer", sample=5, accept=3)
    cert = finish(Review(out, "A. Reviewer", accept=1), findings=1)
    assert cert["decision"] == "APPROVED" and cert["check"]["types_visible"] == {"PATIENT": 1}


def test_review_continues_with_the_same_sample(tmp_path: Path) -> None:
    out = job(tmp_path)
    first = Review(out, "A. Reviewer", sample=4)
    first.answer(first.state["sample"][0], [])
    again = Review(out, "A. Reviewer", sample=9)
    assert again.state["sample"] == first.state["sample"] and len(again.state["answers"]) == 1
    with pytest.raises(SystemExit, match="another reviewer"):
        Review(out, "B. Other")
    with pytest.raises(ValueError, match="not checked yet"):
        again.sign()


def test_a_changed_output_cannot_be_signed_or_verified(tmp_path: Path) -> None:
    out = job(tmp_path)
    review = Review(out, "A. Reviewer", sample=2)
    before = out.read_bytes()
    out.write_bytes(before + b"9,added\r\n")
    with pytest.raises(ValueError, match="changed"):
        finish(review)
    with pytest.raises(SystemExit, match="changed"):
        Review(out, "A. Reviewer")
    out.write_bytes(before)
    review.sign()
    assert verify(out, review.certificate)
    out.write_bytes(before + b" ")
    assert not verify(out, review.certificate)
    with pytest.raises(SystemExit, match="NOT the output"):
        signoff.main(["verify", "--output", str(out), "--certificate", str(review.certificate)])


def test_unfinished_or_foreign_files_are_refused(tmp_path: Path) -> None:
    (tmp_path / "x.csv").write_text("a\n1\n", "utf-8")
    with pytest.raises(SystemExit, match=r"report\.json"):
        Review(tmp_path / "x.csv", "A. Reviewer")
    out = job(tmp_path, "half.csv", 12, "--chunk", "4", "--max-chunks", "1")
    with pytest.raises(SystemExit, match="not finished"):
        Review(out, "A. Reviewer")


def test_invented_values_need_a_labelled_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(KEY_ENV, "test key, not a secret")
    copy = job(tmp_path, "labels.csv")
    for n, extra in enumerate(
        (
            ("--mode", "surrogate"),
            ("--mode", "surrogate", "--patient-field", "mrn"),
            ("--mode", "pseudonym", "--patient-field", "mrn", "--shift-dates"),
        )
    ):
        out = job(tmp_path, f"fake{n}.csv", 12, *extra)
        with pytest.raises(SystemExit, match="--check-copy"):
            Review(out, "A. Reviewer")
        with pytest.raises(SystemExit, match="without invented"):
            Review(out, "A. Reviewer", copy=out)
        review = Review(out, "A. Reviewer", sample=3, copy=copy)
        assert all("[PATIENT]" in dict(r)["note"] for r in review.texts.values())
        cert = finish(review)
        assert cert["output"]["sha256"] == digest(out)
        assert cert["check"]["labelled_copy_sha256"] == digest(copy)
    other = job(tmp_path, "other.csv", 11)
    with pytest.raises(SystemExit, match="does not match"):
        Review(job(tmp_path, "fake9.csv", 12, "--mode", "surrogate"), "A. Reviewer", copy=other)


def test_document_folder(tmp_path: Path) -> None:
    src, out = tmp_path / "notes", tmp_path / "redacted"
    src.mkdir()
    for i in range(3):
        (src / f"{i}.txt").write_text(f"Pt Ayesha Khan, visit {i}", "utf-8")
    docs_cli.main(["--input", str(src), "--output", str(out), "--system", "regex_v2",
                   "--to", "docx"])  # fmt: skip
    review = Review(out, "A. Reviewer")
    assert len(review.texts) == 3 and "[PATIENT]" in review.texts[0][0][1]
    finish(review)
    assert verify(out, tmp_path / "redacted.certificate.json")
    (out / "0001.docx").unlink()
    assert not verify(out, tmp_path / "redacted.certificate.json")


def test_every_field_is_shown(tmp_path: Path) -> None:
    p = tmp_path / "a.jsonl"
    p.write_text(json.dumps({"text": "x", "n": 4, "tags": ["Khan"], "none": None}) + "\n", "utf-8")
    assert list(records(p)) == [[("text", "x"), ("n", "4"), ("tags", '["Khan"]')]]
    p = tmp_path / "a.csv"
    p.write_text("a,b\n1,2,extra\n", "utf-8")
    assert list(records(p)) == [[("a", "1"), ("b", "2"), ("(no column name)", "extra")]]


def test_upper_limit() -> None:
    assert upper_limit(0, 100, 10_000) == pytest.approx(0.0295, abs=1e-4)  # "rule of three"
    assert upper_limit(2, 50, 50) == 0.04  # everything was read: no guess needed
    assert upper_limit(5, 5, 10) == 1.0
    assert upper_limit(1, 100, 10_000) > upper_limit(0, 100, 10_000)


def test_page_api(tmp_path: Path) -> None:
    out = job(tmp_path)
    review = Review(out, "A. Reviewer", sample=2)
    client = TestClient(create_app(review), base_url="http://127.0.0.1")
    assert client.get("/api/state", headers={"host": "evil.example"}).status_code == 400
    outside = next(i for i in range(12) if i not in review.texts)
    assert client.get(f"/api/record/{outside}").status_code == 404
    assert client.post(f"/api/record/{outside}", json={"found": []}).status_code == 422
    a, b = review.state["sample"]
    assert client.post(f"/api/record/{a}", json={"found": ["NOT_A_TYPE"]}).status_code == 422
    assert client.post("/api/sign", json={"agree": True}).status_code == 409
    for index in (a, b):
        assert client.post(f"/api/record/{index}", json={"found": []}).status_code == 200
    assert client.post("/api/sign", json={"agree": False}).status_code == 422
    assert client.post("/api/sign", json={"agree": True}).json()["decision"] == "APPROVED"
    assert client.post(f"/api/record/{a}", json={"found": ["DATE"]}).status_code == 422
    assert client.post("/api/sign", json={"agree": True}).status_code == 409

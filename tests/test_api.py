"""Web API (Milestone 10): endpoints, limits, and that text never leaks into logs/errors."""

from __future__ import annotations

import logging
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from privymed.api import app as api
from privymed.api.examples import EXAMPLES

SECRET = "Zarina Qadeer"  # a synthetic name we can search for in logs and error bodies
NOTE = f"Pt {SECRET} seen 05/03/2024. Call 0300-1234567 or zarina.q@mailbox.pk."
needs_model = pytest.mark.skipif(not api._model_ready(), reason="run privymed-onnx-export")


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    import os

    os.environ["PRIVYMED_WARMUP"] = "0"
    with TestClient(api.app, raise_server_exceptions=False) as c:
        yield c


def test_health_and_systems(client: TestClient) -> None:
    h = client.get("/api/health")
    assert h.status_code == 200 and h.json()["status"] == "ok"
    s = client.get("/api/systems").json()
    assert {x["name"] for x in s["systems"]} == {"hybrid", "onnx", "regex"}
    assert s["modes"] == ["mask", "label", "surrogate"]
    assert "SYNTHETIC" in s["disclaimer"]
    assert h.headers["cache-control"] == "no-store"
    assert h.headers["x-content-type-options"] == "nosniff"


def test_examples_are_detected_and_synthetic(client: TestClient) -> None:
    ex = client.get("/api/examples").json()
    assert [e["id"] for e in ex] == [e["id"] for e in EXAMPLES]
    for e in ex:
        r = client.post("/api/redact", json={"text": e["text"], "system": "regex"})
        assert r.status_code == 200 and r.json()["spans"]


@pytest.mark.parametrize("mode", ["mask", "label", "surrogate"])
def test_redact_regex_all_modes(client: TestClient, mode: str) -> None:
    r = client.post("/api/redact", json={"text": NOTE, "system": "regex", "mode": mode})
    assert r.status_code == 200
    body = r.json()
    labels = {s["label"] for s in body["spans"]}
    assert {"PHONE", "EMAIL", "DATE"} <= labels
    assert "0300-1234567" not in body["redacted_text"]
    if mode == "mask":
        assert len(body["redacted_text"]) == len(NOTE)
    for rep in body["replacements"]:  # offsets are consistent with both texts
        assert 0 <= rep["start"] < rep["end"] <= len(NOTE)
        assert 0 <= rep["new_start"] <= rep["new_end"] <= len(body["redacted_text"])


@needs_model
def test_redact_hybrid_finds_the_name(client: TestClient) -> None:
    r = client.post("/api/redact", json={"text": NOTE, "system": "hybrid", "indexed": True})
    body = r.json()
    assert r.status_code == 200
    assert SECRET not in body["redacted_text"]
    assert "[PATIENT_1]" in body["redacted_text"]
    assert body["timing_ms"]["detect"] >= 0


def test_offsets_are_python_code_points(client: TestClient) -> None:
    text = "Note \U0001f600 for Dr. Imran Malik, phone 0300-1234567."  # emoji = 2 UTF-16 units
    body = client.post("/api/redact", json={"text": text, "system": "regex"}).json()
    phone = next(s for s in body["spans"] if s["label"] == "PHONE")
    assert text[phone["start"] : phone["end"]] == "0300-1234567"


def test_limits(client: TestClient) -> None:
    too_long = "a" * (api.MAX_CHARS + 1)
    r = client.post("/api/redact", json={"text": too_long, "system": "regex"})
    assert r.status_code == 413
    big = client.post(
        "/api/redact",
        content=b"{" + b" " * (api.MAX_BODY_BYTES + 1) + b"}",
        headers={"content-type": "application/json"},
    )
    assert big.status_code == 413


def test_validation_errors_do_not_echo_input(client: TestClient) -> None:
    r = client.post("/api/redact", json={"text": NOTE, "system": "nope"})
    assert r.status_code == 422
    assert SECRET not in r.text and "0300" not in r.text
    r = client.post("/api/redact", json={"text": NOTE, "mode": "shred"})
    assert r.status_code == 422 and SECRET not in r.text


def test_text_never_logged(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        client.post("/api/redact", json={"text": NOTE, "system": "regex", "mode": "surrogate"})
        client.post("/api/redact", json={"text": NOTE, "system": "nope"})
    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert "redact system=regex" in logged  # counts are logged ...
    for value in (SECRET, "0300-1234567", "zarina.q@mailbox.pk", "05/03/2024"):
        assert value not in logged  # ... text and values are not


def test_unexpected_error_returns_generic_500(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    class Boom:
        def detect(self, text: str) -> list[object]:
            raise ValueError(f"bad span in {text}")  # message contains the text

    monkeypatch.setitem(api._detectors, "regex", Boom())
    with caplog.at_level(logging.DEBUG):
        r = client.post("/api/redact", json={"text": NOTE, "system": "regex"})
    assert r.status_code == 500 and r.json() == {"detail": "internal error"}
    assert SECRET not in r.text
    assert SECRET not in "\n".join(rec.getMessage() for rec in caplog.records)

"""Web API (Milestone 10): endpoints, limits, and that text never leaks into logs/errors."""

from __future__ import annotations

import json
import logging
import socket
import threading
import time
from collections.abc import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient

from privymed.api import app as api
from privymed.api.examples import EXAMPLES

SECRET = "Zarina Qadeer"  # a synthetic name we can search for in logs and error bodies
NOTE = f"Pt {SECRET} seen 05/03/2024. Call 0300-1234567 or zarina.q@mailbox.pk."
SECRET_VALUES = (SECRET, "0300-1234567", "zarina.q@mailbox.pk", "05/03/2024")
needs_model = pytest.mark.skipif(not api.available("hybrid"), reason="run privymed-onnx-export")


class Boom:
    """A detector whose exception message contains the request text."""

    def detect(self, text: str) -> list[object]:
        raise ValueError(f"bad span in {text}")


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with pytest.MonkeyPatch.context() as mp:  # review M10-M7: env restored afterwards
        mp.setenv("PRIVYMED_WARMUP", "0")
        with TestClient(api.app, raise_server_exceptions=False) as c:
            yield c


@pytest.fixture
def clean_state() -> Iterator[None]:
    """Tests that patch detectors / failures restore the module state."""
    detectors, failed = dict(api._detectors), set(api._failed)
    yield
    api._detectors.clear()
    api._detectors.update(detectors)
    api._failed.clear()
    api._failed.update(failed)


def _logged(caplog: pytest.LogCaptureFixture) -> str:
    return "\n".join(
        r.getMessage() + (str(r.exc_info[1]) if r.exc_info else "") for r in caplog.records
    )


# ------------------------------------------------------------------ endpoints
def test_health_systems_and_headers(client: TestClient) -> None:
    h = client.get("/api/health")
    assert h.status_code == 200 and h.json()["status"] == "ok"
    s = client.get("/api/systems").json()
    assert {x["name"] for x in s["systems"]} == {"hybrid", "hybrid_v1", "onnx", "regex"}
    assert s["modes"] == ["mask", "label", "surrogate"]
    assert "SYNTHETIC" in s["disclaimer"] and s["max_chars"] == api.MAX_CHARS
    assert h.headers["cache-control"] == "no-store"
    assert h.headers["x-content-type-options"] == "nosniff"
    assert "base-uri 'none'" in h.headers["content-security-policy"]
    assert "unsafe-inline" not in h.headers["content-security-policy"]


def test_unknown_api_path_is_json_404_and_docs_disabled(client: TestClient) -> None:
    r = client.get("/api/nope")
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/json")
    assert client.get("/api/docs").status_code == 404
    assert client.get("/api/openapi.json").status_code == 200


def test_examples_are_detected(client: TestClient) -> None:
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
    assert {"PHONE", "EMAIL", "DATE"} <= {s["label"] for s in body["spans"]}
    assert "0300-1234567" not in body["redacted_text"]
    assert body["mode"] == mode and body["system"] == "regex"
    if mode == "mask":
        assert len(body["redacted_text"]) == len(NOTE)
    for rep in body["replacements"]:
        assert 0 <= rep["start"] < rep["end"] <= len(NOTE)
        assert 0 <= rep["new_start"] <= rep["new_end"] <= len(body["redacted_text"])


@needs_model
def test_redact_hybrid_v1_and_onnx_share_one_session(client: TestClient) -> None:
    r = client.post("/api/redact", json={"text": NOTE, "system": "hybrid_v1", "indexed": True})
    assert r.status_code == 200
    assert SECRET not in r.json()["redacted_text"]
    assert "[PATIENT_1]" in r.json()["redacted_text"]
    assert client.post("/api/redact", json={"text": NOTE, "system": "onnx"}).status_code == 200
    assert api._detectors["hybrid_v1"].model is api._detectors["onnx"]  # type: ignore[attr-defined]


def test_offsets_are_python_code_points(client: TestClient) -> None:
    text = "Note \U0001f600 for Dr. Imran Malik, phone 0300-1234567."
    body = client.post("/api/redact", json={"text": text, "system": "regex"}).json()
    phone = next(s for s in body["spans"] if s["label"] == "PHONE")
    assert text[phone["start"] : phone["end"]] == "0300-1234567"


# ------------------------------------------------------------------ limits
def test_text_and_body_limits(client: TestClient) -> None:
    too_long = "a" * (api.MAX_CHARS + 1)
    r = client.post("/api/redact", json={"text": too_long, "system": "regex"})
    assert r.status_code == 413
    big = client.post(
        "/api/redact",
        content=b"{" + b" " * (api.MAX_BODY_BYTES + 1) + b"}",
        headers={"content-type": "application/json"},
    )
    assert big.status_code == 413 and big.headers["cache-control"] == "no-store"


def test_chunked_body_cannot_bypass_the_limit(client: TestClient) -> None:
    # No Content-Length (transfer-encoding: chunked), a short valid text and a huge body of
    # JSON whitespace: only the byte counter in PrivacyGuard can reject this (without it the
    # whole body is buffered and the request succeeds).
    def chunks() -> Iterator[bytes]:
        yield b'{"system": "regex",'
        for _ in range(api.MAX_BODY_BYTES // 1000 + 5):
            yield b" " * 1000
        yield b'"text": "Call 0300-1234567."}'

    r = client.post("/api/redact", content=chunks(), headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_busy_server_returns_503(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api, "_slots", threading.BoundedSemaphore(1))
    monkeypatch.setattr(api, "QUEUE_TIMEOUT_S", 0.01)
    api._slots.acquire()  # the only slot is taken
    r = client.post("/api/redact", json={"text": NOTE, "system": "regex"})
    assert r.status_code == 503 and SECRET not in r.text


def test_concurrent_requests(client: TestClient) -> None:
    results: list[int] = []

    def call() -> None:
        r = client.post("/api/redact", json={"text": NOTE, "system": "regex"})
        results.append(r.status_code)

    threads = [threading.Thread(target=call) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results == [200] * 8


def test_unavailable_model_returns_503(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, clean_state: None
) -> None:
    api._detectors.pop("onnx", None)
    monkeypatch.setattr(api, "available", lambda name: name == "regex")
    r = client.post("/api/redact", json={"text": NOTE, "system": "onnx"})
    assert r.status_code == 503


def test_failed_warmup_marks_system_unavailable(
    monkeypatch: pytest.MonkeyPatch, clean_state: None
) -> None:
    api._detectors.clear()
    monkeypatch.setitem(api.SYSTEMS["hybrid"], "factory", lambda: Boom())
    monkeypatch.setitem(api.SYSTEMS["onnx"], "factory", lambda: Boom())
    monkeypatch.setattr(api, "available", lambda name: name not in api._failed)
    monkeypatch.setenv("PRIVYMED_WARMUP", "1")
    with TestClient(api.app) as c:
        health = c.get("/api/health").json()["systems"]
    assert not health["hybrid"]["available"] and not health["onnx"]["available"]
    assert health["regex"]["available"]


# ------------------------------------------------------------------ no echo, no logging
@pytest.mark.parametrize(
    ("content", "ctype"),
    [
        (f'{{"text": ["{NOTE}"]}}', "application/json"),  # non-string text
        (f'{{"text": {{"a": "{NOTE}"}}}}', "application/json"),
        (f'{{"text": "{NOTE}", "system": "nope"}}', "application/json"),
        (f'{{"text": "{NOTE}"', "application/json"),  # malformed JSON
        (f'{{"text": "{NOTE}"}}', "text/plain"),  # wrong content type
    ],
)
def test_errors_never_echo_input(client: TestClient, content: str, ctype: str) -> None:
    r = client.post("/api/redact", content=content.encode(), headers={"content-type": ctype})
    assert r.status_code in (400, 422)
    for value in SECRET_VALUES:
        assert value not in r.text


def test_lone_surrogate_rejected_without_logging(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    body = '{"text": "Pt ' + SECRET + ' \\ud800 0300-1234567", "system": "regex"}'
    with caplog.at_level(logging.DEBUG):
        r = client.post("/api/redact", content=body, headers={"content-type": "application/json"})
    assert r.status_code == 422 and SECRET not in r.text
    assert SECRET not in _logged(caplog)


def test_text_never_logged(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        client.post("/api/redact", json={"text": NOTE, "system": "regex", "mode": "surrogate"})
        client.post("/api/redact?note=" + SECRET.replace(" ", "+"), json={"text": NOTE})
    logged = _logged(caplog)
    assert "redact system=regex" in logged and "POST /api/redact" in logged
    for value in SECRET_VALUES:
        assert value not in logged  # counts and paths are logged; text, values, queries not


def test_exception_firewall_in_process(
    client: TestClient, caplog: pytest.LogCaptureFixture, clean_state: None
) -> None:
    api._detectors["regex"] = Boom()  # type: ignore[assignment]
    with caplog.at_level(logging.DEBUG):
        r = client.post("/api/redact", json={"text": NOTE, "system": "regex"})
    assert r.status_code == 500 and r.json() == {"detail": "internal error"}
    assert r.headers["cache-control"] == "no-store"
    assert SECRET not in r.text and SECRET not in _logged(caplog)


def test_exception_firewall_with_real_uvicorn(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch, clean_state: None
) -> None:
    """Review M10-C1: TestClient hides what uvicorn logs; run a real server in-process."""
    import uvicorn

    monkeypatch.setenv("PRIVYMED_WARMUP", "0")
    api._detectors["regex"] = Boom()  # type: ignore[assignment]
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(api.app, host="127.0.0.1", port=port, log_config=None, access_log=True)
    )
    thread = threading.Thread(target=server.run, daemon=True)
    with caplog.at_level(logging.DEBUG):
        thread.start()
        deadline = time.time() + 20
        while not server.started and time.time() < deadline:
            time.sleep(0.05)
        r = httpx.post(
            f"http://127.0.0.1:{port}/api/redact", json={"text": NOTE, "system": "regex"}
        )
        server.should_exit = True
        thread.join(timeout=20)
    assert r.status_code == 500 and SECRET not in r.text
    logged = _logged(caplog)
    assert "unhandled ValueError" in logged
    for value in SECRET_VALUES:
        assert value not in logged


# ------------------------------------------------------------------ plan 004: reviewed spans
def _span(text: str, value: str, label: str) -> dict[str, object]:
    start = text.index(value)
    return {"start": start, "end": start + len(value), "label": label}


def test_reviewed_spans_are_used_as_given(client: TestClient) -> None:
    spans = [_span(NOTE, SECRET, "PATIENT"), _span(NOTE, "seen", "HOSPITAL")]  # one FP kept
    r = client.post("/api/redact", json={"text": NOTE, "system": "regex", "spans": spans})
    body = r.json()
    assert r.status_code == 200 and body["reviewed"] is True
    assert body["redacted_text"].startswith("Pt [PATIENT] [HOSPITAL] 05/03/2024. Call 0300-1234567")
    assert [(s["start"], s["end"], s["label"]) for s in body["spans"]] == [
        (s["start"], s["end"], s["label"]) for s in spans
    ]
    plain = client.post("/api/redact", json={"text": NOTE, "system": "regex"}).json()
    assert plain["reviewed"] is False and "[PHONE]" in plain["redacted_text"]


def test_no_spans_reviewed_leaves_the_text_unchanged(client: TestClient) -> None:
    r = client.post("/api/redact", json={"text": NOTE, "system": "regex", "spans": []})
    assert r.status_code == 200 and r.json()["redacted_text"] == NOTE


@pytest.mark.parametrize(
    "bad",
    [
        [{"start": 0, "end": 999, "label": "PATIENT"}],  # out of bounds
        [{"start": 5, "end": 3, "label": "PATIENT"}],  # reversed
        [{"start": -1, "end": 3, "label": "PATIENT"}],  # negative
        [{"start": 3, "end": 8, "label": "NOT_A_TYPE"}],
        [{"start": 3, "end": 3, "label": "PATIENT"}],  # empty
    ],
)
def test_invalid_reviewed_spans_are_refused_without_echo(
    client: TestClient, bad: list[dict[str, object]]
) -> None:
    r = client.post("/api/redact", json={"text": NOTE, "system": "regex", "spans": bad})
    assert r.status_code == 422
    assert not any(v in r.text for v in SECRET_VALUES)


def test_reviewed_span_count_is_capped(client: TestClient) -> None:
    many = [{"start": 0, "end": 2, "label": "ID"}] * (api.MAX_REVIEWED_SPANS + 1)
    r = client.post("/api/redact", json={"text": NOTE, "system": "regex", "spans": many})
    assert r.status_code == 422


def test_overlapping_reviewed_spans_are_merged_like_predictions(client: TestClient) -> None:
    a, b = _span(NOTE, SECRET, "PATIENT"), _span(NOTE, SECRET.split()[-1], "STAFF")
    r = client.post("/api/redact", json={"text": NOTE, "system": "regex", "spans": [a, b]})
    assert r.status_code == 200 and r.json()["redacted_text"].startswith("Pt [PATIENT] seen")


def test_worst_case_reviewed_body_fits_the_limit(client: TestClient) -> None:
    text = "\U0001f600" * api.MAX_CHARS  # 4 UTF-8 bytes per character
    spans = [{"start": 9999, "end": 10000, "label": "HOSPITAL"}] * api.MAX_REVIEWED_SPANS
    payload = {"text": text, "system": "regex", "mode": "label", "spans": spans}
    body = json.dumps(payload, ensure_ascii=False).encode()
    r = client.post("/api/redact", content=body, headers={"content-type": "application/json"})
    assert r.status_code == 200, r.status_code


def test_legacy_policy_also_redacts_default_on_v2_types() -> None:
    v1_only = ["PATIENT", "STAFF", "DATE", "PHONE", "EMAIL", "CNIC", "ID", "ADDRESS", "HOSPITAL"]
    allowed = api.policy_labels(v1_only, "hybrid")
    assert {"GOV_ID", "FINANCIAL", "GROUP", "LOCATION"} <= allowed
    assert not {"AGE", "OCCUPATION", "EMPLOYER"} & allowed
    assert api.policy_labels(v1_only, "hybrid_v1") == set(v1_only)  # model v1.2: unchanged
    assert api.policy_labels([*v1_only, "AGE"], "hybrid") == {*v1_only, "AGE"}  # a v2 policy


def test_default_hybrid_falls_back_to_v1_without_the_v2_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(api, "available", lambda name: name != "hybrid")
    assert api.resolve_system("hybrid") == "hybrid_v1"
    assert api.resolve_system("regex") == "regex"

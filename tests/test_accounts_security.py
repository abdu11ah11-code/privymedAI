"""Regression tests for the plan-001 security review (P001-I1..I4, M1..M9)."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from privymed.api import app as api
from privymed.api import auth_routes
from privymed.api.accounts import ARGON2, AccountStore, LoginLimiter, Policy

NOTE = "Pt Zarina Qadeer seen 05/03/2024. Call 0300-1234567."
PW = "correct horse battery"


@pytest.fixture
def db(tmp_path: Path) -> Iterator[AccountStore]:
    s = AccountStore(tmp_path / "accounts.db")
    a = s.create_institute("Alpha Hospital")
    b = s.create_institute("Beta Clinic")
    s.create_user(a, "sana", PW, "admin")
    s.create_user(a, "bilal", PW, "researcher")
    s.create_user(b, "omar", PW, "admin")
    s.set_policy(a, Policy(labels=("PATIENT", "STAFF"), mode="mask", system="regex", indexed=False))
    auth_routes.set_store(s)
    auth_routes.limiter.failures.clear()
    yield s
    auth_routes.set_store(None)
    s.close()


@pytest.fixture
def client(db: AccountStore, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("PRIVYMED_WARMUP", "0")
    with TestClient(api.app, raise_server_exceptions=False) as c:
        yield c


def sign_in(client: TestClient, username: str) -> str:
    r = client.post("/api/auth/login", json={"username": username, "password": PW})
    assert r.status_code == 200, r.text
    return str(r.json()["csrf"])


# ------------------------------------------------------------------ I1: no silent fallback
@pytest.mark.parametrize("how", ["deleted", "expired", "idle", "garbage"])
def test_stale_session_is_refused_not_downgraded(
    client: TestClient, db: AccountStore, how: str
) -> None:
    csrf = sign_in(client, "bilal")
    if how == "deleted":
        db.delete_user(
            1,
            db.list_users(1)[0]["id"]
            if db.list_users(1)[0]["username"] == "bilal"
            else db.list_users(1)[1]["id"],
        )
    elif how == "expired":
        db._x("UPDATE sessions SET expires = 0")
    elif how == "idle":
        db._x("UPDATE sessions SET last_seen = ?", (time.time() - 2 * 3600,))
    else:
        client.cookies.clear()
        client.cookies.set(auth_routes.COOKIE, "not-a-real-token", path="/api")
    r = client.post(
        "/api/redact", json={"text": NOTE, "mode": "label"}, headers={"x-csrf-token": csrf}
    )
    assert r.status_code == 401  # not a 200 in the request's own mode
    assert client.get("/api/me").status_code == 401


def test_policy_applied_flag(client: TestClient) -> None:
    anon = client.post("/api/redact", json={"text": NOTE, "system": "regex"}).json()
    assert anon["policy_applied"] is False
    csrf = sign_in(client, "bilal")
    body = client.post("/api/redact", json={"text": NOTE}, headers={"x-csrf-token": csrf}).json()
    assert body["policy_applied"] is True and body["mode"] == "mask"


# ------------------------------------------------------------------ I2: bounded sign-in cost
def test_argon2_parameters_are_explicit(db: AccountStore) -> None:
    stored = db._q("SELECT password_hash FROM users WHERE username = 'sana'")[0]["password_hash"]
    assert f"m={ARGON2['memory_cost']},t={ARGON2['time_cost']},p={ARGON2['parallelism']}" in stored


def test_sign_in_is_gated(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    gate = threading.BoundedSemaphore(1)
    gate.acquire()  # all sign-in slots busy
    monkeypatch.setattr(auth_routes, "_login_slots", gate)
    monkeypatch.setattr(auth_routes, "LOGIN_WAIT_S", 0.01)
    r = client.post("/api/auth/login", json={"username": "sana", "password": PW})
    assert r.status_code == 503


@pytest.mark.parametrize("password", ["x" * 100_000, "a\ud800b"])
def test_oversized_or_invalid_password_is_cheap_and_safe(client: TestClient, password: str) -> None:
    import json

    body = json.dumps({"username": "sana", "password": password})
    r = client.post("/api/auth/login", content=body, headers={"content-type": "application/json"})
    assert r.status_code in (401, 413)
    assert "\\ud800" not in r.text


# ------------------------------------------------------------------ I3: bounded limiter
def test_limiter_is_bounded_and_evicts() -> None:
    lim = LoginLimiter(per_key=5, per_address=10_000, window_s=0.2, max_keys=50)
    for i in range(500):
        lim.failed(f"user{i}" + "x" * 1000, f"10.0.0.{i % 7}")
    assert len(lim.failures) <= 50
    assert all(len(k) < 120 for k in lim.failures)  # usernames truncated in keys
    time.sleep(0.25)
    lim.blocked("user1", "10.0.0.1")
    assert "u:user1|10.0.0.1" not in lim.failures  # empty queues dropped


def test_per_address_limit_blocks_username_spraying() -> None:
    lim = LoginLimiter(per_key=5, per_address=30)
    for i in range(30):
        lim.failed(f"user{i}", "203.0.113.9")
    assert lim.blocked("someone-new", "203.0.113.9")
    assert not lim.blocked("someone-new", "198.51.100.1")


# ------------------------------------------------------------------ I4: login required mode
def test_require_login_refuses_anonymous_redaction(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api, "REQUIRE_LOGIN", True)
    assert client.post("/api/redact", json={"text": NOTE}).status_code == 401
    csrf = sign_in(client, "bilal")
    assert (
        client.post("/api/redact", json={"text": NOTE}, headers={"x-csrf-token": csrf}).status_code
        == 200
    )


# ------------------------------------------------------------------ minor findings
def test_generic_message_for_existing_username(client: TestClient) -> None:
    csrf = sign_in(client, "omar")
    r = client.post("/api/institute/users", json={"username": "sana", "password": PW},
                    headers={"x-csrf-token": csrf})  # fmt: skip
    assert r.status_code == 422 and r.json()["detail"] == "username or email unavailable"


def test_new_sign_in_ends_previous_session(client: TestClient, db: AccountStore) -> None:
    sign_in(client, "sana")
    sign_in(client, "sana")
    assert len(db._q("SELECT 1 FROM sessions")) == 1


def test_surrogate_password_on_add_user_is_not_echoed(client: TestClient) -> None:
    import json

    csrf = sign_in(client, "sana")
    body = json.dumps({"username": "nida", "password": "abc\ud800defghijk"})
    r = client.post("/api/institute/users", content=body,
                    headers={"content-type": "application/json", "x-csrf-token": csrf})  # fmt: skip
    assert r.status_code == 422 and "codec" not in r.text and "\\ud800" not in r.text


def test_secure_cookie_flag_from_env(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRIVYMED_SECURE_COOKIES", "1")
    r = client.post("/api/auth/login", json={"username": "sana", "password": PW})
    assert "secure" in r.headers["set-cookie"].lower()


def test_logout_needs_csrf_for_a_valid_session(client: TestClient) -> None:
    sign_in(client, "sana")
    assert client.post("/api/auth/logout").status_code == 403
    assert client.get("/api/me").status_code == 200  # still signed in


def test_user_role_cannot_manage_users(client: TestClient, db: AccountStore) -> None:
    csrf = sign_in(client, "bilal")
    h = {"x-csrf-token": csrf}
    assert (
        client.post(
            "/api/institute/users", json={"username": "x1x", "password": PW}, headers=h
        ).status_code
        == 403
    )
    assert client.delete("/api/institute/users/1", headers=h).status_code == 403
    assert client.get("/api/institute/admin-events").status_code == 403


def test_policy_and_audit_isolated_between_institutes(client: TestClient, db: AccountStore) -> None:
    csrf = sign_in(client, "omar")
    assert client.get("/api/institute/policy").json()["mode"] == "label"  # Beta's own default
    body = {
        "labels": ["PATIENT", "STAFF", "DATE"],
        "mode": "label",
        "system": "onnx",
        "indexed": True,
    }
    assert (
        client.put("/api/institute/policy", json=body, headers={"x-csrf-token": csrf}).status_code
        == 200
    )
    assert db.get_policy(1).mode == "mask"  # Alpha unchanged
    client.post(
        "/api/redact", json={"text": NOTE, "system": "regex"}, headers={"x-csrf-token": csrf}
    )
    assert all(r["username"] == "omar" for r in client.get("/api/institute/audit").json())


def test_admin_actions_are_logged_without_free_text(client: TestClient, db: AccountStore) -> None:
    csrf = sign_in(client, "sana")
    h = {"x-csrf-token": csrf}
    body = {"labels": ["PATIENT", "STAFF"], "mode": "label", "system": "regex", "indexed": True}
    client.put("/api/institute/policy", json=body, headers=h)
    uid = client.post(
        "/api/institute/users", json={"username": "nida", "password": PW}, headers=h
    ).json()["id"]
    client.delete(f"/api/institute/users/{uid}", headers=h)
    actions = [e["action"] for e in client.get("/api/institute/admin-events").json()]
    assert actions == ["user_deleted", "user_created", "policy_updated"]

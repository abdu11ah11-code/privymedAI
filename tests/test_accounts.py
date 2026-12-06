"""Institute accounts and policies (plan 001): the acceptance tests from
plans/001-institute-policies.md, against the real FastAPI app with a temporary database."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from privymed.api import app as api
from privymed.api import auth_routes
from privymed.api.accounts import AccountStore, Policy

SECRET = "Zarina Qadeer"
NOTE = f"Pt {SECRET} seen 05/03/2024 by Dr. Imran Malik. Call 0300-1234567, CNIC 35202-1234567-8."
PW = "correct horse battery"


@pytest.fixture
def db(tmp_path: Path) -> Iterator[AccountStore]:
    s = AccountStore(tmp_path / "accounts.db")
    a = s.create_institute("Margalla Teaching Hospital")
    b = s.create_institute("Indus Valley Clinic")
    s.create_user(a, "sana", PW, "admin")
    s.create_user(a, "bilal", PW, "researcher")
    s.create_user(b, "omar", PW, "admin")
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


# ------------------------------------------------------------------ 1. roles and isolation
def test_user_cannot_read_or_change_policy_or_users(client: TestClient) -> None:
    csrf = sign_in(client, "bilal")
    h = {"x-csrf-token": csrf}
    assert client.get("/api/institute/policy").status_code == 403
    body = {"labels": ["PATIENT", "STAFF"], "mode": "mask", "system": "regex", "indexed": False}
    assert client.put("/api/institute/policy", json=body, headers=h).status_code == 403
    assert client.get("/api/institute/users").status_code == 403
    assert client.get("/api/institute/audit").status_code == 403


def test_admins_are_isolated_between_institutes(client: TestClient, db: AccountStore) -> None:
    csrf = sign_in(client, "omar")  # admin of the *other* institute
    names = {u["username"] for u in client.get("/api/institute/users").json()}
    assert names == {"omar"}
    sana = next(u for u in db.list_users(1) if u["username"] == "sana")
    r = client.delete(f"/api/institute/users/{sana['id']}", headers={"x-csrf-token": csrf})
    assert r.status_code == 404  # cannot touch another institute's user
    assert {u["username"] for u in db.list_users(1)} == {"sana", "bilal"}


def test_anonymous_requests_need_sign_in(client: TestClient) -> None:
    for path in ("/api/me", "/api/me/activity", "/api/institute/policy", "/api/institute/audit"):
        assert client.get(path).status_code == 401


# ------------------------------------------------------------------ 2. policy applied
def test_policy_decides_types_mode_and_system(client: TestClient, db: AccountStore) -> None:
    db.set_policy(
        1, Policy(labels=("PATIENT", "STAFF", "PHONE"), mode="mask", system="regex", indexed=False)
    )
    csrf = sign_in(client, "bilal")
    r = client.post(
        "/api/redact",
        json={"text": NOTE, "system": "hybrid", "mode": "label", "indexed": True},
        headers={"x-csrf-token": csrf},
    )
    body = r.json()
    assert r.status_code == 200 and body["system"] == "regex" and body["mode"] == "mask"
    assert {s["label"] for s in body["spans"]} <= {"PATIENT", "STAFF", "PHONE"}
    assert "05/03/2024" in body["redacted_text"]  # DATE switched off: left as is
    assert "35202-1234567-8" in body["redacted_text"]  # CNIC switched off
    assert "0300-1234567" not in body["redacted_text"]


def test_names_cannot_be_switched_off(client: TestClient) -> None:
    csrf = sign_in(client, "sana")
    body = {"labels": ["DATE", "PHONE"], "mode": "label", "system": "regex", "indexed": True}
    r = client.put("/api/institute/policy", json=body, headers={"x-csrf-token": csrf})
    assert r.status_code == 422 and "PATIENT" in r.json()["detail"]


def test_anonymous_demo_unchanged(client: TestClient, db: AccountStore) -> None:
    db.set_policy(
        1, Policy(labels=("PATIENT", "STAFF"), mode="mask", system="regex", indexed=False)
    )
    r = client.post("/api/redact", json={"text": NOTE, "system": "regex", "mode": "label"})
    assert r.json()["mode"] == "label" and "[PHONE]" in r.json()["redacted_text"]


# ------------------------------------------------------------------ 3. no text at rest
def test_database_and_logs_never_hold_text(
    client: TestClient, db: AccountStore, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        csrf = sign_in(client, "bilal")
        for mode in ("label", "mask"):
            db.set_policy(1, Policy(mode=mode, system="regex"))
            client.post("/api/redact", json={"text": NOTE}, headers={"x-csrf-token": csrf})
        client.post("/api/auth/login", json={"username": "bilal", "password": "wrong password!!"})
    events = client.get("/api/me/activity").json()
    assert len(events) == 2 and events[0]["counts"] and events[0]["chars"] == len(NOTE)
    logged = "\n".join(r.getMessage() for r in caplog.records)
    raw = b"".join(p.read_bytes() for p in db.path.parent.glob("accounts.db*"))
    for value in (SECRET, "0300-1234567", "35202-1234567-8", PW, "wrong password!!"):
        assert value not in logged
        assert value.encode() not in raw


# ------------------------------------------------------------------ 4. sessions
def test_cookie_flags_csrf_and_logout(client: TestClient) -> None:
    r = client.post("/api/auth/login", json={"username": "sana", "password": PW})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/api" in cookie
    csrf = r.json()["csrf"]
    body = {"labels": ["PATIENT", "STAFF"], "mode": "mask", "system": "regex", "indexed": False}
    assert client.put("/api/institute/policy", json=body).status_code == 403  # no CSRF header
    assert (
        client.put("/api/institute/policy", json=body, headers={"x-csrf-token": "x"}).status_code
        == 403
    )
    assert client.post("/api/redact", json={"text": NOTE}).status_code == 403  # signed in, no CSRF
    ok = client.put("/api/institute/policy", json=body, headers={"x-csrf-token": csrf})
    assert ok.status_code == 200 and ok.json()["mode"] == "mask"
    assert client.post("/api/auth/logout", headers={"x-csrf-token": csrf}).status_code == 200
    assert client.get("/api/me").status_code == 401


def test_session_tokens_are_stored_hashed_and_expire(db: AccountStore) -> None:
    user = db.authenticate("sana", PW)
    assert user is not None
    token, _ = db.create_session(user)
    raw = b"".join(p.read_bytes() for p in db.path.parent.glob("accounts.db*"))
    assert token.encode() not in raw
    db._x("UPDATE sessions SET expires = 0")
    assert db.session(token) is None


def test_wrong_password_and_rate_limit(client: TestClient) -> None:
    for _ in range(5):
        r = client.post("/api/auth/login", json={"username": "sana", "password": "nope nope nope"})
        assert r.status_code == 401
    r = client.post("/api/auth/login", json={"username": "sana", "password": PW})
    assert r.status_code == 429  # blocked even with the right password
    # another username from the same address is not blocked by sana's failures
    other = client.post("/api/auth/login", json={"username": "bilal", "password": PW})
    assert other.status_code == 200


def test_passwords_hashed_with_argon2_and_validated(db: AccountStore) -> None:
    row = db._q("SELECT password_hash FROM users WHERE username = 'sana'")[0]
    assert row["password_hash"].startswith("$argon2id$")
    with pytest.raises(ValueError):
        db.create_user(1, "short", "123", "researcher")
    with pytest.raises(ValueError):
        db.create_user(1, "Bad Name", PW, "researcher")
    with pytest.raises(ValueError):
        db.create_user(1, "sana", PW, "researcher")  # duplicate


# ------------------------------------------------------------------ admin flows
def test_admin_manages_users_and_sees_audit(client: TestClient) -> None:
    csrf = sign_in(client, "sana")
    h = {"x-csrf-token": csrf}
    r = client.post(
        "/api/institute/users",
        json={"username": "nida", "password": PW, "role": "researcher"},
        headers=h,
    )
    assert r.status_code == 200
    me_id = client.get("/api/me").json()["user"]["id"]
    assert client.delete(f"/api/institute/users/{me_id}", headers=h).status_code == 422
    client.post("/api/redact", json={"text": NOTE}, headers=h)
    audit = client.get("/api/institute/audit").json()
    assert audit and audit[0]["username"] == "sana" and "text" not in audit[0]


def test_admin_cli_creates_accounts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from privymed.api.admin_cli import main

    auth_routes.set_store(AccountStore(tmp_path / "cli.db"))
    monkeypatch.setenv("PRIVYMED_NEW_PASSWORD", PW)
    main(["create-institute", "Test  Clinic"])
    main(["create-user", "--institute", "Test Clinic", "--username", "admin1", "--role", "admin"])
    main(["list"])
    out = capsys.readouterr().out
    assert "Test Clinic: admin1 (admin)" in out and PW not in out
    auth_routes.set_store(None)


def test_policy_still_applies_to_reviewed_spans(client: TestClient, db: AccountStore) -> None:
    db.set_policy(
        1, Policy(labels=("PATIENT", "STAFF"), mode="label", system="regex", indexed=False)
    )
    csrf = sign_in(client, "bilal")
    start = NOTE.index("05/03/2024")
    spans = [{"start": start, "end": start + 10, "label": "DATE"}]  # DATE is off in the policy
    r = client.post(
        "/api/redact",
        json={"text": NOTE, "system": "regex", "spans": spans},
        headers={"x-csrf-token": csrf},
    )
    body = r.json()
    assert r.status_code == 200 and body["reviewed"] and body["policy_applied"]
    assert body["spans"] == [] and body["redacted_text"] == NOTE
    row = db.audit(1, limit=1)[0]
    assert row["counts"] == {} and row["reviewed"] is True
    client.post("/api/redact", json={"text": NOTE}, headers={"x-csrf-token": csrf})
    assert db.audit(1, limit=1)[0]["reviewed"] is False


def test_old_audit_tables_gain_the_reviewed_column(tmp_path: Path) -> None:
    import sqlite3

    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.executescript(
        "CREATE TABLE audit (id INTEGER PRIMARY KEY, at TEXT NOT NULL, institute_id INTEGER NOT "
        "NULL, user_id INTEGER, system TEXT NOT NULL, mode TEXT NOT NULL, chars INTEGER NOT "
        "NULL, counts TEXT NOT NULL);"
        "INSERT INTO audit VALUES (1, 'x', 1, 1, 'regex', 'label', 3, '{}');"
    )
    con.close()
    AccountStore(path)
    con = sqlite3.connect(path)
    assert con.execute("SELECT reviewed FROM audit").fetchone() == (0,)
    con.close()

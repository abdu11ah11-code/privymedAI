"""Plan 002 acceptance tests: five roles (permission matrix), sign-in by email, forced
first-login password change, institutional applications and the legacy-database migration.
All against the real FastAPI app with a temporary database."""

from __future__ import annotations

import copy
import logging
import sqlite3
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from privymed.api import app as api
from privymed.api import auth_routes
from privymed.api.accounts import PERMISSIONS, ROLES, AccountStore, Policy

PW = "correct horse battery"
NEW_PW = "a different long secret"
NOTE = "Pt Zarina Qadeer seen 05/03/2024. Call 0300-1234567."
EMAIL = "rehana.qazi@example.org"


@pytest.fixture
def db(tmp_path: Path) -> Iterator[AccountStore]:
    s = AccountStore(tmp_path / "accounts.db")
    a = s.create_institute("Margalla Teaching Hospital")
    b = s.create_institute("Indus Valley Clinic")
    for role in ROLES:
        s.create_user(a, role, PW, role, email=f"{role}@margalla.example.org")
    s.create_user(a, "owner2", PW, "admin")  # a second admin, a deletion target
    s.create_user(b, "omar", PW, "owner")
    s.set_policy(a, Policy(system="regex"))
    auth_routes.set_store(s)
    for lim in (auth_routes.limiter, auth_routes.apply_limiter, auth_routes.status_limiter):
        lim.failures.clear()
    yield s
    auth_routes.set_store(None)
    s.close()


@pytest.fixture
def client(db: AccountStore, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("PRIVYMED_WARMUP", "0")
    with TestClient(api.app, raise_server_exceptions=False) as c:
        yield c


def sign_in(client: TestClient, who: str, password: str = PW) -> str:
    r = client.post("/api/auth/login", json={"username": who, "password": password})
    assert r.status_code == 200, r.text
    return str(r.json()["csrf"])


def uid(db: AccountStore, username: str) -> int:
    return int(db._q("SELECT id FROM users WHERE username = ?", (username,))[0]["id"])


# ------------------------------------------------------------------ 1. permission matrix
GETS = {
    "view_reports": "/api/institute/summary",
    "manage_policy": "/api/institute/policy",
    "manage_users": "/api/institute/users",
    "view_audit": "/api/institute/audit",
}


@pytest.mark.parametrize("role", ROLES)
def test_permission_matrix(client: TestClient, role: str) -> None:
    csrf = sign_in(client, role)
    me = client.get("/api/me").json()["user"]
    assert set(me["permissions"]) == {p for p, roles in PERMISSIONS.items() if role in roles}
    for perm, path in GETS.items():
        expected = 200 if role in PERMISSIONS[perm] else 403
        assert client.get(path).status_code == expected, (role, path)
    events = client.get("/api/institute/admin-events").status_code
    assert events == (200 if role in PERMISSIONS["view_audit"] else 403)
    r = client.post("/api/redact", json={"text": NOTE}, headers={"x-csrf-token": csrf})
    assert r.status_code == (200 if role in PERMISSIONS["process"] else 403), role


def test_viewer_sees_totals_but_not_events(client: TestClient, db: AccountStore) -> None:
    csrf = sign_in(client, "researcher")
    client.post("/api/redact", json={"text": NOTE}, headers={"x-csrf-token": csrf})
    sign_in(client, "viewer")
    summary = client.get("/api/institute/summary").json()
    assert summary["documents"] == 1 and summary["by_label"]["PHONE"] == 1
    assert client.get("/api/institute/audit").status_code == 403


# ------------------------------------------------------------------ 2. admins vs owner
def test_admin_cannot_manage_admins_or_owner(client: TestClient, db: AccountStore) -> None:
    h = {"x-csrf-token": sign_in(client, "admin")}
    new = {"username": "newadmin", "password": PW, "role": "admin"}
    assert client.post("/api/institute/users", json=new, headers=h).status_code == 403
    owner = {**new, "username": "newowner", "role": "owner"}
    assert client.post("/api/institute/users", json=owner, headers=h).status_code == 403
    for target in ("owner2", "owner"):
        r = client.delete(f"/api/institute/users/{uid(db, target)}", headers=h)
        assert r.status_code == 403, target
    ok = {**new, "username": "newviewer", "role": "viewer"}
    assert client.post("/api/institute/users", json=ok, headers=h).status_code == 200


def test_owner_manages_admins_but_never_owners(client: TestClient, db: AccountStore) -> None:
    h = {"x-csrf-token": sign_in(client, "owner")}
    new = {"username": "newadmin", "password": PW, "role": "admin"}
    assert client.post("/api/institute/users", json=new, headers=h).status_code == 200
    r = client.delete(f"/api/institute/users/{uid(db, 'owner2')}", headers=h)
    assert r.status_code == 200
    owner = {**new, "username": "newowner", "role": "owner"}
    assert client.post("/api/institute/users", json=owner, headers=h).status_code == 403
    r = client.delete(f"/api/institute/users/{uid(db, 'omar')}", headers=h)
    assert r.status_code == 404  # another institute's owner: invisible
    bad = {**new, "username": "x9x", "role": "superuser"}
    assert client.post("/api/institute/users", json=bad, headers=h).status_code == 422


# ------------------------------------------------------------------ 3. sign-in by email
def test_sign_in_by_email(
    client: TestClient, db: AccountStore, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        sign_in(client, "Researcher@Margalla.example.org")
        assert client.get("/api/me").json()["user"]["username"] == "researcher"
        wrong_pw = client.post("/api/auth/login",
                               json={"username": "researcher@margalla.example.org",
                                     "password": "not the password"})  # fmt: skip
        unknown = client.post("/api/auth/login",
                              json={"username": "nobody@margalla.example.org",
                                    "password": PW})  # fmt: skip
    assert wrong_pw.status_code == unknown.status_code == 401
    assert wrong_pw.json() == unknown.json()
    assert "margalla.example.org" not in caplog.text


def test_email_must_be_valid_and_unique(db: AccountStore) -> None:
    from privymed.api.accounts import AccountError

    with pytest.raises(AccountError, match="email"):
        db.create_user(1, "someone", PW, "viewer", email="not-an-email")
    with pytest.raises(AccountError, match="unavailable"):
        db.create_user(1, "someone", PW, "viewer", email="VIEWER@margalla.example.org")


# ------------------------------------------------------------------ 4. forced password change
def test_forced_password_change(client: TestClient, db: AccountStore) -> None:
    h = {"x-csrf-token": sign_in(client, "admin")}
    new = {"username": "nida", "password": PW, "role": "researcher", "email": EMAIL}
    assert client.post("/api/institute/users", json=new, headers=h).status_code == 200

    csrf = sign_in(client, EMAIL)
    old_token = client.cookies.get(auth_routes.COOKIE)
    h = {"x-csrf-token": csrf}
    assert client.get("/api/me").json()["user"]["must_change_password"] is True
    assert client.get("/api/me/activity").status_code == 403
    r = client.post("/api/redact", json={"text": NOTE}, headers=h)
    assert r.status_code == 403 and r.json()["detail"] == "password change required"

    wrong = client.post("/api/auth/password", json={"current": "wrong!", "new": NEW_PW}, headers=h)
    assert wrong.status_code == 403 and wrong.json()["detail"] == "current password is wrong"
    same = client.post("/api/auth/password", json={"current": PW, "new": PW}, headers=h)
    assert same.status_code == 422
    no_csrf = client.post("/api/auth/password", json={"current": PW, "new": NEW_PW})
    assert no_csrf.status_code == 403 and "CSRF" in no_csrf.json()["detail"]

    r = client.post("/api/auth/password", json={"current": PW, "new": NEW_PW}, headers=h)
    assert r.status_code == 200 and r.json()["user"]["must_change_password"] is False
    assert db.session(old_token) is None  # every earlier session ended
    assert client.get("/api/me/activity").status_code == 200  # the fresh session works
    bad = client.post("/api/auth/login", json={"username": "nida", "password": PW})
    assert bad.status_code == 401
    sign_in(client, "nida", NEW_PW)


def test_password_change_ends_other_sessions(db: AccountStore, client: TestClient) -> None:
    other = db.create_session(db.authenticate("reviewer", PW))[0]  # type: ignore[arg-type]
    h = {"x-csrf-token": sign_in(client, "reviewer")}
    r = client.post("/api/auth/password", json={"current": PW, "new": NEW_PW}, headers=h)
    assert r.status_code == 200 and db.session(other) is None


# ------------------------------------------------------------------ 5. applications
APPLICATION: dict[str, Any] = {
    "institution": {"name": "Ravi Research Institute", "kind": "research",
                    "country": "Pakistan", "city": "Lahore"},
    "contact": {"full_name": "Rehana Qazi", "job_title": "Research lead",
                "email": EMAIL, "phone": "+92 42 1234567"},
    "use": {"purpose": "evaluation", "expected_users": "1-5",
            "description": "Evaluate de-identification on our synthetic teaching notes."},
    "data": {"data_kind": "synthetic", "no_real_patient_data": True},
    "account": {"username": "rehana"},
    "declarations": {"information_accurate": True, "research_prototype_understood": True},
}  # fmt: skip


def apply(client: TestClient, body: dict[str, Any] | None = None) -> Any:
    return client.post("/api/applications", json=body or APPLICATION)


def test_application_lifecycle(client: TestClient, db: AccountStore) -> None:
    r = apply(client)
    assert r.status_code == 201
    ref, token = r.json()["reference"], r.json()["token"]
    assert ref.startswith("APP-") and len(token) >= 32
    status = client.post("/api/applications/status", json={"reference": ref, "token": token})
    assert status.json() == {"status": "submitted"}
    wrong = client.post("/api/applications/status", json={"reference": ref, "token": "x" * 32})
    assert wrong.status_code == 404
    stored = db._q("SELECT token_sha256, data FROM applications")[0]
    assert token not in stored["token_sha256"] and token not in stored["data"]

    iid, username, temporary = db.approve_application(ref)
    assert username == "rehana" and db.role_of(iid, uid(db, "rehana")) == "owner"
    status = client.post("/api/applications/status", json={"reference": ref, "token": token})
    assert status.json() == {"status": "approved"}
    h = {"x-csrf-token": sign_in(client, EMAIL, temporary)}
    assert client.get("/api/institute/users").status_code == 403  # must change first
    r = client.post("/api/auth/password", json={"current": temporary, "new": NEW_PW}, headers=h)
    assert r.status_code == 200 and r.json()["institute"]["name"] == "Ravi Research Institute"
    assert {u["username"] for u in client.get("/api/institute/users").json()} == {"rehana"}

    with pytest.raises(ValueError, match="no submitted application"):
        db.approve_application(ref)  # only once
    assert db.delete_application(ref) and db.application(ref) is None


def test_invalid_applications_are_refused_without_echo(client: TestClient) -> None:
    cases = [
        ("data", {"data_kind": "synthetic", "no_real_patient_data": False}),
        ("account", {"username": "Not Valid!"}),
        ("contact", {**APPLICATION["contact"], "email": "rehana-at-example"}),
        ("use", {**APPLICATION["use"], "description": "short"}),
        ("institution", {**APPLICATION["institution"], "kind": "pharmacy"}),
        ("extra", {"anything": 1}),
    ]
    for key, value in cases:
        body = copy.deepcopy(APPLICATION)
        body[key] = value
        r = apply(client, body)
        assert r.status_code == 422, key
        assert "Rehana" not in r.text and "rehana-at-example" not in r.text


def test_rejection_and_duplicate_institute(client: TestClient, db: AccountStore) -> None:
    ref = apply(client).json()["reference"]
    db.reject_application(ref)
    assert db.application(ref)["status"] == "rejected"  # type: ignore[index]
    body = copy.deepcopy(APPLICATION)
    body["institution"]["name"] = "Margalla Teaching Hospital"  # already exists
    ref2 = apply(client, body).json()["reference"]
    with pytest.raises(ValueError, match="institute name unavailable"):
        db.approve_application(ref2)
    body["institution"]["name"] = "Another Clinic"
    body["account"]["username"] = "admin"  # username taken: nothing is half-created
    ref3 = apply(client, body).json()["reference"]
    with pytest.raises(ValueError, match="username or email unavailable"):
        db.approve_application(ref3)
    assert db.institute_id("Another Clinic") is None


def test_application_rate_limit(client: TestClient) -> None:
    codes = [apply(client).status_code for _ in range(6)]
    assert codes == [201] * 5 + [429]


def test_applications_never_logged(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        r = apply(client)
    for secret in ("Rehana", EMAIL, "Ravi Research", r.json()["token"], r.json()["reference"]):
        assert secret not in caplog.text


def test_cli_approves_and_prints_password_once(
    db: AccountStore, client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    from privymed.api.admin_cli import main

    ref = apply(client).json()["reference"]
    main(["applications", "list"])
    main(["applications", "approve", ref])
    out = capsys.readouterr().out
    assert ref in out and "Ravi Research Institute" in out and "temporary password" in out
    with pytest.raises(SystemExit):
        main(["applications", "approve", ref])


# ------------------------------------------------------------------ 6. legacy migration
def test_legacy_database_migrates_without_losing_rows(tmp_path: Path) -> None:
    """admin stays admin, user becomes researcher; sessions and audit rows created *before*
    the migration survive it (no cascade on the rebuild)."""
    path = tmp_path / "legacy2.db"
    tmp = AccountStore(tmp_path / "hashes.db")
    h = tmp._hasher.hash(PW)
    tmp.close()
    old = sqlite3.connect(path)
    old.executescript(
        f"""
        PRAGMA foreign_keys = ON;
        CREATE TABLE institutes (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE,
                                 created TEXT NOT NULL);
        CREATE TABLE users (id INTEGER PRIMARY KEY,
            institute_id INTEGER NOT NULL REFERENCES institutes(id) ON DELETE CASCADE,
            username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('admin', 'user')), created TEXT NOT NULL);
        CREATE TABLE sessions (token_sha256 TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            csrf TEXT NOT NULL, expires REAL NOT NULL, last_seen REAL NOT NULL DEFAULT 0);
        CREATE TABLE audit (id INTEGER PRIMARY KEY, at TEXT NOT NULL,
            institute_id INTEGER NOT NULL REFERENCES institutes(id) ON DELETE CASCADE,
            user_id INTEGER, system TEXT NOT NULL, mode TEXT NOT NULL, chars INTEGER NOT NULL,
            counts TEXT NOT NULL);
        INSERT INTO institutes VALUES (1, 'Old Clinic', '2026-01-01');
        INSERT INTO users VALUES (1, 1, 'boss', '{h}', 'admin', '2026-01-01');
        INSERT INTO users VALUES (2, 1, 'staff', '{h}', 'user', '2026-01-01');
        INSERT INTO audit VALUES (1, '2026-01-01', 1, 2, 'regex', 'label', 10, '{{}}');
        """
    )
    import hashlib

    token = "pre-migration-token"
    now = time.time()
    old.execute(
        "INSERT INTO sessions VALUES (?, 2, 'csrf', ?, ?)",
        (hashlib.sha256(token.encode()).hexdigest(), now + 3600, now),
    )
    old.commit()
    old.close()

    s = AccountStore(path)
    sess = s.session(token)
    assert sess is not None and sess[0].role == "researcher"
    assert len(s.audit(1)) == 1
    assert s.role_of(1, 1) == "admin"
    assert s.authenticate("staff", PW) is not None
    s.close()


# ------------------------------------------------------------------ 7. review fixes (P002)
def test_limiter_counts_long_emails(client: TestClient, db: AccountStore) -> None:
    """Review P002-S1: a 70-character email was recorded under a truncated key and never
    blocked."""
    long_email = "a" * 60 + "@example.org"
    db.create_user(1, "longmail", PW, "viewer", email=long_email)
    codes = [
        client.post(
            "/api/auth/login", json={"username": long_email, "password": "wrong pass 1"}
        ).status_code
        for _ in range(6)
    ]
    assert codes == [401] * 5 + [429]


def test_declarations_must_be_json_true(client: TestClient) -> None:
    """Review P002-P3: lax pydantic accepted 1 for Literal[True]."""
    for value in (1, 1.0, "true"):
        body = copy.deepcopy(APPLICATION)
        body["declarations"]["information_accurate"] = value
        assert apply(client, body).status_code == 422, value


def test_pending_applications_are_capped(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review P002-S2: many addresses cannot fill the database."""
    from privymed.api import accounts

    monkeypatch.setattr(accounts, "MAX_PENDING_APPLICATIONS", 2)
    codes = [apply(client).status_code for _ in range(3)]
    assert codes == [201, 201, 503]


def test_approval_is_atomic(db: AccountStore, client: TestClient) -> None:
    """Review P002-P1: a failure after the institute insert leaves nothing behind, and the
    application stays submitted so the operator can retry (with another username)."""
    ref = apply(client, {**APPLICATION, "account": {"username": "admin"}}).json()["reference"]
    with pytest.raises(ValueError, match="username or email unavailable"):
        db.approve_application(ref)
    assert db.institute_id("Ravi Research Institute") is None
    assert db.application(ref)["status"] == "submitted"  # type: ignore[index]
    iid, owner, _ = db.approve_application(ref, username="rehana.q")  # review P002-S4
    assert owner == "rehana.q" and db.role_of(iid, uid(db, "rehana.q")) == "owner"
    assert db.get_policy(iid).labels  # the default policy was created in the same transaction


def test_logout_and_rate_limit_while_password_change_pending(
    client: TestClient, db: AccountStore
) -> None:
    db.create_user(1, "pending", PW, "viewer", must_change_password=True)
    h = {"x-csrf-token": sign_in(client, "pending")}
    codes = [
        client.post("/api/auth/password", json={"current": "wrong pass", "new": NEW_PW},
                    headers=h).status_code
        for _ in range(6)
    ]  # fmt: skip
    assert codes == [403] * 5 + [429]
    assert client.post("/api/auth/logout", headers=h).status_code == 200
    assert client.get("/api/me").status_code == 401


def test_status_lookups_are_rate_limited(client: TestClient) -> None:
    ref = apply(client).json()["reference"]
    codes = {
        client.post(
            "/api/applications/status", json={"reference": ref, "token": "x" * 32}
        ).status_code
        for _ in range(31)
    }
    assert codes == {404, 429}


def test_duplicate_email_through_the_api(client: TestClient) -> None:
    h = {"x-csrf-token": sign_in(client, "owner")}
    body = {
        "username": "dupe",
        "password": PW,
        "role": "viewer",
        "email": "VIEWER@margalla.example.org",
    }
    r = client.post("/api/institute/users", json=body, headers=h)
    assert r.status_code == 422 and r.json()["detail"] == "username or email unavailable"


def test_failed_migration_rolls_back(tmp_path: Path) -> None:
    """Review P002-P2: a dangling reference aborts the rebuild before COMMIT; the legacy
    table is untouched and the next start tries again."""
    path = tmp_path / "broken.db"
    old = sqlite3.connect(path)
    old.executescript(
        """
        CREATE TABLE institutes (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE,
                                 created TEXT NOT NULL);
        CREATE TABLE users (id INTEGER PRIMARY KEY,
            institute_id INTEGER NOT NULL REFERENCES institutes(id) ON DELETE CASCADE,
            username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('admin', 'user')), created TEXT NOT NULL);
        INSERT INTO users VALUES (1, 99, 'orphan', 'x', 'user', '2026-01-01');
        """
    )
    old.close()
    with pytest.raises(RuntimeError, match="dangling"):
        AccountStore(path)
    check = sqlite3.connect(path)
    sql = check.execute("SELECT sql FROM sqlite_master WHERE name = 'users'").fetchone()[0]
    assert "'user'" in sql and check.execute("SELECT role FROM users").fetchone()[0] == "user"
    check.close()


def test_migrated_database_reopens_unchanged(tmp_path: Path, db: AccountStore) -> None:
    """Re-opening a current database does not migrate again; new columns have defaults."""
    path = db.path
    db.close()
    again = AccountStore(path)
    row = again._q("SELECT email, must_change_password FROM users WHERE username = 'owner2'")[0]
    assert row["email"] is None and row["must_change_password"] == 0
    again.close()

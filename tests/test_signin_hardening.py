"""Sign-in hardening (owner request 2026-12-01):

* a per-account failure budget keyed by user id (unknown identifiers by a hash of the
  lower-cased identifier), refused with 429 + Retry-After rather than by sleeping;
* username and email share one budget; unknown users cost the same (dummy Argon2 verify);
* a one-time warning when X-Forwarded-For arrives without PRIVYMED_FORWARDED_ALLOW_IPS;
* ``privymed-admin reset-password`` (also for owners);
* a start-up warning for non-loopback binds without secure cookies.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from privymed.api import admin_cli, auth_routes
from privymed.api import app as api
from privymed.api.accounts import MIN_PASSWORD, AccountStore, LoginLimiter

PW = "correct horse battery"
WRONG = "not the password"


class Clock:
    def __init__(self) -> None:
        self.t = 1_000_000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def db(tmp_path: Path) -> Iterator[AccountStore]:
    s = AccountStore(tmp_path / "accounts.db")
    a = s.create_institute("Alpha Hospital")
    s.create_user(a, "sana", PW, "owner", email="sana@example.org")
    s.create_user(a, "bilal", PW, "researcher")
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


@pytest.fixture
def addresses(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Lets a test choose the client address of the next request (TestClient has one)."""
    current = ["198.51.100.1"]
    monkeypatch.setattr(auth_routes, "_address", lambda _request: current[0])
    return current


def login(client: TestClient, who: str, password: str = PW) -> Any:
    return client.post("/api/auth/login", json={"username": who, "password": password})


def user_id(db: AccountStore, username: str) -> int:
    return int(db._q("SELECT id FROM users WHERE username = ?", (username,))[0]["id"])


# ------------------------------------------------------------------ limiter (unit)
def test_account_budget_spans_addresses_and_backs_off_exponentially() -> None:
    clock = Clock()
    lim = LoginLimiter(account_free=10, backoff_base_s=30, backoff_max_s=900, clock=clock)
    for i in range(10):
        assert lim.retry_after("acct:1:0", f"10.0.0.{i}", account=True) == 0
        lim.failed("acct:1:0", f"10.0.0.{i}", account=True)
    # The 11th try from a fresh address is refused: the budget belongs to the account.
    assert lim.retry_after("acct:1:0", "10.0.0.99", account=True) == pytest.approx(30)
    clock.t += 30
    assert lim.retry_after("acct:1:0", "10.0.0.99", account=True) == 0
    lim.failed("acct:1:0", "10.0.0.99", account=True)
    assert lim.retry_after("acct:1:0", "10.0.0.98", account=True) == pytest.approx(60)


def test_account_backoff_is_capped_and_ages_out() -> None:
    clock = Clock()
    lim = LoginLimiter(
        account_free=2, backoff_base_s=30, backoff_max_s=120, account_window_s=3600, clock=clock
    )
    for i in range(12):
        clock.t += 1000  # always after the previous wait
        lim.failed("acct:7:0", f"10.1.0.{i}", account=True)
    assert lim.retry_after("acct:7:0", "10.9.9.9", account=True) <= 120
    clock.t += 3600 + 1000
    assert lim.retry_after("acct:7:0", "10.9.9.9", account=True) == 0


def test_success_clears_the_account_and_pair_budgets() -> None:
    lim = LoginLimiter(per_key=5, account_free=3, clock=Clock())
    for _ in range(5):
        lim.failed("acct:1:0", "10.0.0.1", account=True)
    assert lim.retry_after("acct:1:0", "10.0.0.1", account=True) > 0
    lim.succeeded("acct:1:0", "10.0.0.1")
    assert lim.retry_after("acct:1:0", "10.0.0.2", account=True) == 0


def test_pair_retry_after_counts_down_to_the_oldest_failure() -> None:
    clock = Clock()
    lim = LoginLimiter(per_key=2, window_s=900, clock=clock)
    lim.failed("acct:1:0", "10.0.0.1")
    clock.t += 100
    lim.failed("acct:1:0", "10.0.0.1")
    assert lim.retry_after("acct:1:0", "10.0.0.1") == pytest.approx(800)


def test_limiter_keys_hold_no_identifier_text() -> None:
    lim = LoginLimiter()
    lim.failed("unk:" + "a" * 64, "10.0.0.1", account=True)
    assert all("sana" not in k and len(k) < 120 for k in lim.failures)


# ------------------------------------------------------------------ sign-in (integration)
def test_one_account_from_many_addresses_gets_429_with_retry_after(
    client: TestClient, addresses: list[str]
) -> None:
    for i in range(auth_routes.limiter.account_free):
        addresses[0] = f"203.0.113.{i}"
        assert login(client, "bilal", WRONG).status_code == 401
    addresses[0] = "203.0.113.200"
    r = login(client, "bilal", PW)  # even the right password waits out the back-off
    assert r.status_code == 429
    assert int(r.headers["retry-after"]) >= 1
    addresses[0] = "203.0.113.201"
    assert login(client, "sana").status_code == 200  # other accounts are unaffected


def test_username_and_email_share_one_budget(client: TestClient, addresses: list[str]) -> None:
    for who in ["sana", "sana@example.org", "SANA", "sana@example.org", "sana"]:
        assert login(client, who, WRONG).status_code == 401
    r = login(client, "sana@example.org", PW)
    assert r.status_code == 429 and "retry-after" in r.headers


def test_unknown_identifiers_behave_like_known_ones(
    client: TestClient, addresses: list[str]
) -> None:
    """No user enumeration: the same status codes and the same back-off for both."""
    seen: dict[str, list[int]] = {}
    for who in ["bilal", "nobody-here"]:
        codes = []
        for i in range(auth_routes.limiter.account_free + 1):
            addresses[0] = f"192.0.2.{i}" if who == "bilal" else f"192.0.2.{100 + i}"
            codes.append(login(client, who, WRONG).status_code)
        seen[who] = codes
    assert seen["bilal"] == seen["nobody-here"]
    assert seen["bilal"][-1] == 429


def test_unknown_users_cost_one_argon2_verification(
    client: TestClient, db: AccountStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    real = db._verify

    def counting(stored: str, password: str) -> bool:
        calls.append(stored)
        return real(stored, password)

    monkeypatch.setattr(db, "_verify", counting)
    login(client, "nobody-here", WRONG)
    login(client, "bilal", WRONG)
    login(client, "bad name!", WRONG)  # implausible identifier: still one verification
    assert len(calls) == 3
    assert calls[0] == db._dummy_hash and calls[2] == db._dummy_hash


def test_a_refused_attempt_does_no_hashing_and_does_not_sleep(
    client: TestClient, db: AccountStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    for _ in range(auth_routes.limiter.per_key):
        login(client, "bilal", WRONG)
    calls: list[str] = []

    def never(*_args: object) -> bool:
        calls.append("verify")
        return False

    monkeypatch.setattr(db, "_verify", never)
    monkeypatch.setattr(time, "sleep", lambda *_: pytest.fail("slept in a request"))
    r = login(client, "bilal", PW)
    assert r.status_code == 429 and calls == []


def test_password_change_limit_also_answers_retry_after(client: TestClient) -> None:
    r = login(client, "bilal")
    headers = {"X-CSRF-Token": r.json()["csrf"]}
    body = {"current": WRONG, "new": "another good password"}
    for _ in range(auth_routes.limiter.per_key):
        assert client.post("/api/auth/password", json=body, headers=headers).status_code == 403
    r = client.post("/api/auth/password", json=body, headers=headers)
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1


# ------------------------------------------------------------------ X-Forwarded-For warning
def test_forwarded_header_without_trusted_proxy_warns_once(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.delenv("PRIVYMED_FORWARDED_ALLOW_IPS", raising=False)
    monkeypatch.setattr(auth_routes, "_xff_warned", False)
    with caplog.at_level(logging.WARNING):
        for _ in range(3):
            client.post("/api/auth/login", json={"username": "bilal", "password": WRONG},
                        headers={"X-Forwarded-For": "203.0.113.77"})  # fmt: skip
    warnings = [r for r in caplog.records if "X-Forwarded-For" in r.getMessage()]
    assert len(warnings) == 1
    assert "203.0.113.77" not in caplog.text  # no client address in the log


def test_no_forwarded_warning_when_the_proxy_is_configured(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("PRIVYMED_FORWARDED_ALLOW_IPS", "10.0.0.5")
    monkeypatch.setattr(auth_routes, "_xff_warned", False)
    with caplog.at_level(logging.WARNING):
        client.post("/api/auth/login", json={"username": "bilal", "password": WRONG},
                    headers={"X-Forwarded-For": "203.0.113.77"})  # fmt: skip
    assert not [r for r in caplog.records if "X-Forwarded-For" in r.getMessage()]


# ------------------------------------------------------------------ password reset
def test_reset_password_for_an_owner(
    client: TestClient, db: AccountStore, addresses: list[str]
) -> None:
    uid = user_id(db, "sana")  # the owner: the account nobody else can recover
    csrf = login(client, "sana").json()["csrf"]
    for _ in range(auth_routes.limiter.per_key):
        login(client, "sana", WRONG)  # the owner forgot it, then got locked out
    assert login(client, "sana", PW).status_code == 429

    temp = db.reset_password(uid)

    assert len(temp) >= MIN_PASSWORD and temp != db.reset_password(uid)  # fresh each time
    temp = db.reset_password(uid)
    # Old sessions are gone (the CSRF token belongs to an ended session).
    assert client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf}).status_code == 200
    assert db._q("SELECT COUNT(*) AS n FROM sessions WHERE user_id = ?", (uid,))[0]["n"] == 0
    # The failure count no longer applies: same address, sign-in works at once.
    assert login(client, "sana", PW).status_code == 401  # the old password is dead
    r = login(client, "sana", temp)
    assert r.status_code == 200 and r.json()["user"]["must_change_password"] is True


def test_reset_is_in_the_admin_log_by_id_only(db: AccountStore) -> None:
    uid = user_id(db, "bilal")
    db.reset_password(uid)
    events = db.admin_events(1)
    assert events[0]["action"] == "password_reset" and events[0]["target_id"] == uid
    assert events[0]["actor"] == "operator"
    raw = db._q("SELECT * FROM admin_events WHERE action = 'password_reset'")[0]
    assert "bilal" not in str(dict(raw))


def test_reset_of_an_unknown_user_is_refused(db: AccountStore) -> None:
    with pytest.raises(ValueError):
        db.reset_password(9999)


def test_admin_cli_reset_password(
    db: AccountStore, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("PRIVYMED_DB", str(db.path))
    monkeypatch.setattr(admin_cli, "store", lambda: AccountStore(db.path))
    admin_cli.main(["reset-password", "--username", "sana"])
    out = capsys.readouterr().out
    temp = [
        line.split(": ", 1)[1] for line in out.splitlines() if line.startswith("Temporary password")
    ]
    assert len(temp) == 1 and len(temp[0]) >= MIN_PASSWORD
    assert out.count(temp[0]) == 1  # printed once
    assert db.authenticate("sana", temp[0]) is not None
    with pytest.raises(SystemExit, match="no such user"):
        admin_cli.main(["reset-password", "--username", "nobody-here"])


def test_existing_databases_gain_the_auth_epoch_column(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    AccountStore(path).close()
    con = sqlite3.connect(path)
    con.execute("ALTER TABLE users DROP COLUMN auth_epoch")
    con.close()
    store = AccountStore(path)
    cols = {r["name"] for r in store._q("PRAGMA table_info(users)")}
    store.close()
    assert "auth_epoch" in cols


# ------------------------------------------------------------------ start-up warning
@pytest.mark.parametrize(
    ("host", "secure", "warns"),
    [
        ("0.0.0.0", None, True),
        ("192.0.2.10", "0", True),
        ("0.0.0.0", "1", False),
        ("127.0.0.1", None, False),
        ("::1", None, False),
        ("localhost", None, False),
    ],
)
def test_startup_warns_for_public_binds_without_secure_cookies(
    host: str, secure: str | None, warns: bool
) -> None:
    found = api.startup_warnings(host, secure)
    assert bool(found) is warns
    assert all("PRIVYMED_SECURE_COOKIES" in w for w in found)

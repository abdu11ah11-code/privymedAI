"""Institute accounts, sessions, redaction policies and the audit log (plan 001).

Storage is SQLite (standard library). By design **no column can hold document text**: the
audit log stores who, when, which system/mode, the number of characters and the number of
entities per type — nothing else (acceptance test: the database file never contains
submitted text).

Security choices:
* passwords hashed with Argon2id (argon2-cffi defaults); unknown usernames still run a hash
  verification so response time does not reveal which usernames exist;
* sessions are random 256-bit tokens; only their SHA-256 is stored, so a copied database
  cannot be used to log in; sessions expire (``SESSION_HOURS``);
* every session has its own CSRF token, required on state-changing requests;
* failed logins are rate-limited per username and client address.

Policy: an institute admin chooses which entity types are redacted, the mode and the system.
PATIENT and STAFF can never be switched off (owner decision, plan 001).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from privymed.schema import EntityType

ROLES = ("admin", "user")
MODES = ("mask", "label", "surrogate")
SYSTEMS = ("hybrid", "onnx", "regex")
ALL_LABELS = tuple(t.value for t in EntityType)
LOCKED_LABELS = frozenset({"PATIENT", "STAFF"})  # always redacted (owner decision)
SESSION_HOURS = 8
MIN_PASSWORD = 10
USERNAME = re.compile(r"^[a-z0-9][a-z0-9_.-]{2,31}$")
MAX_FAILURES = 5
FAILURE_WINDOW_S = 15 * 60

SCHEMA = """
CREATE TABLE IF NOT EXISTS institutes (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    institute_id INTEGER NOT NULL REFERENCES institutes(id) ON DELETE CASCADE,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'user')),
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_sha256 TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    csrf TEXT NOT NULL,
    expires REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS policies (
    institute_id INTEGER PRIMARY KEY REFERENCES institutes(id) ON DELETE CASCADE,
    labels TEXT NOT NULL,
    mode TEXT NOT NULL,
    system TEXT NOT NULL,
    indexed INTEGER NOT NULL,
    updated TEXT NOT NULL,
    updated_by INTEGER
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    institute_id INTEGER NOT NULL REFERENCES institutes(id) ON DELETE CASCADE,
    user_id INTEGER,
    system TEXT NOT NULL,
    mode TEXT NOT NULL,
    chars INTEGER NOT NULL,
    counts TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class User:
    id: int
    username: str
    role: str
    institute_id: int
    institute: str


@dataclass(frozen=True)
class Policy:
    labels: tuple[str, ...] = ALL_LABELS
    mode: str = "label"
    system: str = "hybrid"
    indexed: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {"labels": list(self.labels), "mode": self.mode, "system": self.system,
                "indexed": self.indexed, "locked_labels": sorted(LOCKED_LABELS)}  # fmt: skip


def _now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class AccountStore:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.executescript(SCHEMA)
        self._lock = threading.Lock()
        self._hasher = PasswordHasher()
        self._dummy_hash = self._hasher.hash(secrets.token_urlsafe(16))

    def close(self) -> None:
        self._db.close()

    def _q(self, sql: str, args: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return list(self._db.execute(sql, args).fetchall())

    def _x(self, sql: str, args: tuple[Any, ...] = ()) -> int:
        with self._lock:
            cur = self._db.execute(sql, args)
            return int(cur.lastrowid or 0)

    # ---------------------------------------------------------------- institutes and users
    def create_institute(self, name: str) -> int:
        name = " ".join(name.split())
        if not 2 <= len(name) <= 80:
            raise ValueError("institute name must be 2-80 characters")
        iid = self._x("INSERT INTO institutes (name, created) VALUES (?, ?)", (name, _now()))
        self.set_policy(iid, Policy())
        return iid

    def create_user(self, institute_id: int, username: str, password: str, role: str) -> int:
        if role not in ROLES:
            raise ValueError("role must be admin or user")
        if not USERNAME.match(username):
            raise ValueError("username: 3-32 lowercase letters, digits, . _ -")
        if len(password) < MIN_PASSWORD:
            raise ValueError(f"password must be at least {MIN_PASSWORD} characters")
        if not self._q("SELECT 1 FROM institutes WHERE id = ?", (institute_id,)):
            raise ValueError("unknown institute")
        try:
            return self._x(
                "INSERT INTO users (institute_id, username, password_hash, role, created) "
                "VALUES (?, ?, ?, ?, ?)",
                (institute_id, username, self._hasher.hash(password), role, _now()),
            )
        except sqlite3.IntegrityError:
            raise ValueError("username already exists") from None

    def _user(self, where: str, arg: Any) -> User | None:
        rows = self._q(
            "SELECT u.id, u.username, u.role, u.institute_id, i.name AS institute "
            f"FROM users u JOIN institutes i ON i.id = u.institute_id WHERE {where}",
            (arg,),
        )
        if not rows:
            return None
        r = rows[0]
        return User(r["id"], r["username"], r["role"], r["institute_id"], r["institute"])

    def list_users(self, institute_id: int) -> list[dict[str, Any]]:
        rows = self._q(
            "SELECT id, username, role, created FROM users "
            "WHERE institute_id = ? ORDER BY username",
            (institute_id,),
        )
        return [dict(r) for r in rows]

    def delete_user(self, institute_id: int, user_id: int) -> bool:
        """Deletes only within the given institute (tenant isolation)."""
        with self._lock:
            cur = self._db.execute(
                "DELETE FROM users WHERE id = ? AND institute_id = ?", (user_id, institute_id)
            )
            return cur.rowcount > 0

    # ---------------------------------------------------------------- authentication
    def authenticate(self, username: str, password: str) -> User | None:
        rows = self._q("SELECT id, password_hash FROM users WHERE username = ?", (username,))
        stored = rows[0]["password_hash"] if rows else self._dummy_hash
        try:
            self._hasher.verify(stored, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return None
        if not rows:
            return None
        if self._hasher.check_needs_rehash(stored):
            self._x("UPDATE users SET password_hash = ? WHERE id = ?",
                    (self._hasher.hash(password), rows[0]["id"]))  # fmt: skip
        return self._user("u.id = ?", rows[0]["id"])

    def create_session(self, user: User) -> tuple[str, str]:
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        self._x("DELETE FROM sessions WHERE expires < ?", (time.time(),))
        self._x("INSERT INTO sessions (token_sha256, user_id, csrf, expires) VALUES (?, ?, ?, ?)",
                (_sha(token), user.id, csrf, time.time() + SESSION_HOURS * 3600))  # fmt: skip
        return token, csrf

    def session(self, token: str | None) -> tuple[User, str] | None:
        if not token:
            return None
        rows = self._q("SELECT user_id, csrf, expires FROM sessions WHERE token_sha256 = ?",
                       (_sha(token),))  # fmt: skip
        if not rows:
            return None
        if rows[0]["expires"] < time.time():
            self.end_session(token)
            return None
        user = self._user("u.id = ?", rows[0]["user_id"])
        return (user, rows[0]["csrf"]) if user else None

    def end_session(self, token: str) -> None:
        self._x("DELETE FROM sessions WHERE token_sha256 = ?", (_sha(token),))

    # ---------------------------------------------------------------- policy
    def get_policy(self, institute_id: int) -> Policy:
        rows = self._q("SELECT * FROM policies WHERE institute_id = ?", (institute_id,))
        if not rows:
            return Policy()
        r = rows[0]
        return Policy(tuple(json.loads(r["labels"])), r["mode"], r["system"], bool(r["indexed"]))

    def set_policy(self, institute_id: int, policy: Policy, by: int | None = None) -> Policy:
        labels = tuple(lab for lab in ALL_LABELS if lab in set(policy.labels))
        if set(policy.labels) - set(ALL_LABELS):
            raise ValueError("unknown entity type in policy")
        if not set(labels) >= LOCKED_LABELS:
            raise ValueError("PATIENT and STAFF are always redacted and cannot be switched off")
        if policy.mode not in MODES or policy.system not in SYSTEMS:
            raise ValueError("unknown mode or system")
        self._x(
            "INSERT INTO policies "
            "(institute_id, labels, mode, system, indexed, updated, updated_by) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(institute_id) DO UPDATE SET "
            "labels = excluded.labels, mode = excluded.mode, system = excluded.system, "
            "indexed = excluded.indexed, updated = excluded.updated, "
            "updated_by = excluded.updated_by",
            (institute_id, json.dumps(labels), policy.mode, policy.system, int(policy.indexed),
             _now(), by),
        )  # fmt: skip
        return self.get_policy(institute_id)

    # ---------------------------------------------------------------- audit (counts only)
    def record(
        self, user: User, system: str, mode: str, chars: int, counts: dict[str, int]
    ) -> None:
        clean = {str(k): int(v) for k, v in counts.items() if k in ALL_LABELS}
        row = (_now(), user.institute_id, user.id, system, mode, int(chars), json.dumps(clean))
        self._x(
            "INSERT INTO audit (at, institute_id, user_id, system, mode, chars, counts) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            row,
        )

    def audit(
        self, institute_id: int, user_id: int | None = None, limit: int = 200
    ) -> list[dict[str, Any]]:
        sql = ("SELECT a.at, a.system, a.mode, a.chars, a.counts, u.username FROM audit a "
               "LEFT JOIN users u ON u.id = a.user_id WHERE a.institute_id = ?")  # fmt: skip
        args: tuple[Any, ...] = (institute_id,)
        if user_id is not None:
            sql += " AND a.user_id = ?"
            args += (user_id,)
        rows = self._q(sql + " ORDER BY a.id DESC LIMIT ?", (*args, limit))
        return [{**dict(r), "counts": json.loads(r["counts"])} for r in rows]


@dataclass
class LoginLimiter:
    """At most ``MAX_FAILURES`` failed logins per key in ``FAILURE_WINDOW_S``."""

    failures: dict[str, deque[float]] = field(default_factory=lambda: defaultdict(deque))
    lock: threading.Lock = field(default_factory=threading.Lock)

    def blocked(self, key: str) -> bool:
        with self.lock:
            q = self.failures[key]
            while q and q[0] < time.time() - FAILURE_WINDOW_S:
                q.popleft()
            return len(q) >= MAX_FAILURES

    def failed(self, key: str) -> None:
        with self.lock:
            self.failures[key].append(time.time())

    def succeeded(self, key: str) -> None:
        with self.lock:
            self.failures.pop(key, None)


def same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())

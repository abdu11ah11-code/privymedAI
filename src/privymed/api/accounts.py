"""Institute accounts, sessions, redaction policies and the audit log (plan 001).

Storage is SQLite (standard library, parameterised queries only). By design **no column can
hold document text**: the redaction audit stores who, when, which system/mode, the number of
characters and the number of entities per type; the admin log stores fixed action names.

Security choices (see docs/THREAT_MODEL.md):
* passwords hashed with Argon2id at explicit OWASP parameters (19 MiB, t=2, p=1 — the library
  default of 64 MiB let unauthenticated sign-in attempts exhaust memory: review P001-I2);
  credentials of the wrong shape are refused before any hashing; unknown usernames still run
  a hash verification so timing does not reveal which usernames exist;
* sessions are random 256-bit tokens stored only as SHA-256; absolute lifetime
  ``SESSION_HOURS`` and idle timeout ``IDLE_MINUTES``; expired rows are purged;
* every session has its own CSRF token, required on state-changing requests;
* failed sign-ins are refused (429 + Retry-After) per account+address, per address and,
  with a growing back-off, per account from any address (``LoginLimiter``).

Policy: an institute admin chooses which entity types are redacted, the mode and the system.
PATIENT and STAFF can never be switched off (owner decision, plan 001).

Plan 002 adds five roles checked through ``PERMISSIONS`` (never by role name in the API),
sign-in by username or email, a forced password change for accounts whose password someone
else chose, and institutional applications approved by the operator (``privymed-admin``).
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
from collections import OrderedDict, deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from privymed.schema import OFF_BY_DEFAULT, EntityType

ROLES = ("owner", "admin", "reviewer", "researcher", "viewer")
# Plan 002: the API checks permissions, never role names. Owners are never created via the API.
PERMISSIONS: dict[str, frozenset[str]] = {
    "process": frozenset({"owner", "admin", "reviewer", "researcher"}),
    "view_reports": frozenset({"owner", "admin", "reviewer", "viewer"}),
    "view_audit": frozenset({"owner", "admin", "reviewer"}),
    "manage_users": frozenset({"owner", "admin"}),
    "manage_policy": frozenset({"owner", "admin"}),
    "manage_admins": frozenset({"owner"}),
    # Plan 005: institute datasets (synthetic only). Browsing and saving need only a session.
    "manage_datasets": frozenset({"owner", "admin"}),
    "decide_requests": frozenset({"owner", "admin"}),
    "request_access": frozenset({"owner", "admin", "reviewer", "researcher"}),
}
MODES = ("mask", "label", "surrogate")
SYSTEMS = ("hybrid", "hybrid_v1", "onnx", "regex")
ALL_LABELS = tuple(t.value for t in EntityType)
# A new policy redacts every type except those off by default (PKLI P2: AGE, OCCUPATION,
# EMPLOYER).
DEFAULT_LABELS = tuple(t.value for t in EntityType if t not in OFF_BY_DEFAULT)
LOCKED_LABELS = frozenset({"PATIENT", "STAFF"})  # always redacted (owner decision)
SESSION_HOURS = 8
IDLE_MINUTES = 60
MIN_PASSWORD = 10
MAX_PASSWORD = 256  # bounds hashing work per request
USERNAME = re.compile(r"^[a-z0-9][a-z0-9_.-]{2,31}$")
EMAIL = re.compile(r"^[a-z0-9._%+-]{1,64}@[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,24}$")
MAX_EMAIL = 254
MAX_PENDING_APPLICATIONS = 500  # review P002-S2: bounds what a distributed spammer can store
ADMIN_ACTIONS = (
    "policy_updated", "user_created", "user_deleted", "password_reset",
    # plan 005 (ids only)
    "dataset_created", "dataset_updated", "dataset_published", "dataset_unpublished",
    "dataset_deleted", "file_uploaded", "file_deleted", "request_approved", "request_rejected",
)  # fmt: skip
OPERATOR_ACTOR = 0  # admin-log actor id for the operator CLI (no user account)
ARGON2 = {"time_cost": 2, "memory_cost": 19_456, "parallelism": 1}  # OWASP: 19 MiB, t=2, p=1

USERS_COLUMNS = """
    id INTEGER PRIMARY KEY,
    institute_id INTEGER NOT NULL REFERENCES institutes(id) ON DELETE CASCADE,
    username TEXT NOT NULL UNIQUE,
    email TEXT UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('owner', 'admin', 'reviewer', 'researcher', 'viewer')),
    must_change_password INTEGER NOT NULL DEFAULT 0,
    created TEXT NOT NULL,
    auth_epoch INTEGER NOT NULL DEFAULT 0
"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS institutes (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS users ({USERS_COLUMNS});
CREATE TABLE IF NOT EXISTS sessions (
    token_sha256 TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    csrf TEXT NOT NULL,
    expires REAL NOT NULL,
    last_seen REAL NOT NULL DEFAULT 0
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
    counts TEXT NOT NULL,
    reviewed INTEGER NOT NULL DEFAULT 0  -- plan 004: spans supplied by the user, no detection
);
CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY,
    reference TEXT NOT NULL UNIQUE,
    token_sha256 TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('submitted', 'approved', 'rejected')),
    data TEXT NOT NULL,
    created TEXT NOT NULL,
    decided TEXT,
    institute_id INTEGER REFERENCES institutes(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS datasets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,  -- ids never reused (review P005-M1)
    institute_id INTEGER NOT NULL REFERENCES institutes(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    specialty TEXT NOT NULL,
    access TEXT NOT NULL CHECK (access IN ('open', 'request')),
    status TEXT NOT NULL CHECK (status IN ('draft', 'published')),
    created TEXT NOT NULL,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    updated TEXT NOT NULL,
    published TEXT,
    declared_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    declared TEXT
);
CREATE TABLE IF NOT EXISTS dataset_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,  -- ids never reused (review P005-M1)
    dataset_id INTEGER NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
    institute_id INTEGER NOT NULL REFERENCES institutes(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('txt', 'csv', 'jsonl', 'json')),
    size INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    uploaded TEXT NOT NULL,
    uploaded_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    UNIQUE (dataset_id, name)
);
CREATE TABLE IF NOT EXISTS saved_datasets (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    dataset_id INTEGER NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
    saved TEXT NOT NULL,
    PRIMARY KEY (user_id, dataset_id)
);
CREATE TABLE IF NOT EXISTS access_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,  -- ids never reused (review P005-M1)
    dataset_id INTEGER NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    reason TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'rejected', 'withdrawn')),
    created TEXT NOT NULL,
    decided TEXT,
    decided_by INTEGER REFERENCES users(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS admin_events (
    id INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    institute_id INTEGER NOT NULL REFERENCES institutes(id) ON DELETE CASCADE,
    actor_id INTEGER,
    action TEXT NOT NULL,
    target_id INTEGER
);
""".replace("{USERS_COLUMNS}", USERS_COLUMNS)


class AccountError(ValueError):
    """A validation error whose message is safe to show (never echoes input)."""


@dataclass(frozen=True)
class User:
    """A signed-in account: who it is, its role and its institute."""

    id: int
    username: str
    role: str
    institute_id: int
    institute: str
    email: str | None = None
    must_change_password: bool = False

    def can(self, permission: str) -> bool:
        """Whether this user's role holds ``permission`` (a key of ``PERMISSIONS``)."""
        return self.role in PERMISSIONS[permission]

    @property
    def permissions(self) -> list[str]:
        """Every permission this user holds, in the order of ``PERMISSIONS``."""
        return [p for p in PERMISSIONS if self.can(p)]


@dataclass(frozen=True)
class Policy:
    """An institute's redaction defaults: labels to hide, mode, system, numbering."""

    labels: tuple[str, ...] = DEFAULT_LABELS
    mode: str = "label"
    system: str = "hybrid"
    indexed: bool = True

    def to_dict(self) -> dict[str, Any]:
        """The policy as JSON for the API, with the labels that can never be turned off."""
        return {"labels": list(self.labels), "mode": self.mode, "system": self.system,
                "indexed": self.indexed, "locked_labels": sorted(LOCKED_LABELS)}  # fmt: skip


def _now() -> str:
    """The current UTC time as ISO text, to the second."""
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def _sha(token: str) -> str:
    """SHA-256 of a token, so session and application tokens are stored only as hashes."""
    return hashlib.sha256(token.encode()).hexdigest()


def normalise_email(email: str | None) -> str | None:
    """Lower-cased email, None when empty; raises AccountError if malformed."""
    if email is None or not email.strip():
        return None
    email = email.strip().lower()
    if len(email) > MAX_EMAIL or not EMAIL.match(email):
        raise AccountError("email address is not valid")
    return email


def plausible_credentials(identifier: str, password: str) -> bool:
    """Shape check before any hashing (review P001-I2/I3/M3). The identifier is a username
    or an email address (plan 002)."""
    if "@" in identifier:
        shaped = len(identifier) <= MAX_EMAIL and EMAIL.match(identifier) is not None
    else:
        shaped = USERNAME.match(identifier) is not None
    if not shaped or len(password) > MAX_PASSWORD:
        return False
    try:
        password.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


class AccountStore:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.executescript(SCHEMA)
        columns = {r["name"] for r in self._db.execute("PRAGMA table_info(sessions)")}
        if "last_seen" not in columns:  # databases created before the idle timeout
            self._db.execute("ALTER TABLE sessions ADD COLUMN last_seen REAL NOT NULL DEFAULT 0")
        users_sql = self._db.execute("SELECT sql FROM sqlite_master WHERE name = 'users'")
        if "'researcher'" not in users_sql.fetchone()["sql"]:  # databases before plan 002
            self._migrate_users()
        user_columns = {r["name"] for r in self._db.execute("PRAGMA table_info(users)")}
        if "auth_epoch" not in user_columns:  # databases before the password reset
            self._db.execute("ALTER TABLE users ADD COLUMN auth_epoch INTEGER NOT NULL DEFAULT 0")
        audit_columns = {r["name"] for r in self._db.execute("PRAGMA table_info(audit)")}
        if "reviewed" not in audit_columns:  # databases before plan 004
            self._db.execute("ALTER TABLE audit ADD COLUMN reviewed INTEGER NOT NULL DEFAULT 0")
        self._lock = threading.Lock()
        self._hasher = PasswordHasher(
            time_cost=ARGON2["time_cost"],
            memory_cost=ARGON2["memory_cost"],
            parallelism=ARGON2["parallelism"],
        )
        self._dummy_hash = self._hasher.hash(secrets.token_urlsafe(16))

    def close(self) -> None:
        self._db.close()

    def _migrate_users(self) -> None:
        """Plan 002: SQLite cannot alter a CHECK constraint, so the users table is rebuilt
        (role 'user' becomes 'researcher'). Foreign keys are off during the rebuild, otherwise
        dropping the old table would cascade-delete every session and audit link.
        The foreign-key check runs *before* COMMIT; any error rolls the whole rebuild back
        (review P002-P2), so a failed start leaves the old database untouched."""
        db = self._db
        db.execute("PRAGMA foreign_keys = OFF")  # only effective outside a transaction
        try:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute(f"CREATE TABLE users_v2 ({USERS_COLUMNS})")
                db.execute(
                    "INSERT INTO users_v2 (id, institute_id, username, password_hash, role, "
                    "created) SELECT id, institute_id, username, password_hash, "
                    "CASE role WHEN 'user' THEN 'researcher' ELSE role END, created FROM users"
                )
                db.execute("DROP TABLE users")
                db.execute("ALTER TABLE users_v2 RENAME TO users")
                if db.execute("PRAGMA foreign_key_check").fetchall():
                    raise RuntimeError("account database migration found dangling references")
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        finally:
            db.execute("PRAGMA foreign_keys = ON")

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        """Several statements that must all happen or none (reviews P002-P1, P002-P5)."""
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise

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
            raise AccountError("institute name must be 2-80 characters")
        iid = self._x("INSERT INTO institutes (name, created) VALUES (?, ?)", (name, _now()))
        self.set_policy(iid, Policy())
        return iid

    def institute_id(self, name: str) -> int | None:
        rows = self._q("SELECT id FROM institutes WHERE name = ?", (" ".join(name.split()),))
        return int(rows[0]["id"]) if rows else None

    def create_user(
        self,
        institute_id: int,
        username: str,
        password: str,
        role: str,
        email: str | None = None,
        must_change_password: bool = False,
    ) -> int:
        if role not in ROLES:
            raise AccountError("role must be one of: " + ", ".join(ROLES))
        email = normalise_email(email)
        if not USERNAME.match(username):
            raise AccountError("username: 3-32 lowercase letters, digits, . _ -")
        check_password(password)
        if not self._q("SELECT 1 FROM institutes WHERE id = ?", (institute_id,)):
            raise AccountError("unknown institute")
        try:
            return self._x(
                "INSERT INTO users (institute_id, username, email, password_hash, role, "
                "must_change_password, created) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (institute_id, username, email, self._hasher.hash(password), role,
                 int(must_change_password), _now()),
            )  # fmt: skip
        except sqlite3.IntegrityError:
            # Usernames and emails are global, so this reveals that one exists somewhere; the
            # message stays generic (review P001-M1; accepted, see docs/THREAT_MODEL.md).
            raise AccountError("username or email unavailable") from None

    def user_by_id(self, user_id: int) -> User | None:
        rows = self._q(
            "SELECT u.id, u.username, u.role, u.institute_id, i.name AS institute, u.email, "
            "u.must_change_password FROM users u JOIN institutes i ON i.id = u.institute_id "
            "WHERE u.id = ?",
            (user_id,),
        )
        if not rows:
            return None
        r = rows[0]
        return User(r["id"], r["username"], r["role"], r["institute_id"], r["institute"],
                    r["email"], bool(r["must_change_password"]))  # fmt: skip

    def list_users(self, institute_id: int) -> list[dict[str, Any]]:
        rows = self._q(
            "SELECT id, username, email, role, must_change_password, created FROM users "
            "WHERE institute_id = ? ORDER BY username",
            (institute_id,),
        )
        return [{**dict(r), "must_change_password": bool(r["must_change_password"])}
                for r in rows]  # fmt: skip

    def role_of(self, institute_id: int, user_id: int) -> str | None:
        """The role of a user *in this institute* (None if not a member: tenant isolation)."""
        rows = self._q("SELECT role FROM users WHERE id = ? AND institute_id = ?",
                       (user_id, institute_id))  # fmt: skip
        return str(rows[0]["role"]) if rows else None

    def delete_user(self, institute_id: int, user_id: int) -> bool:
        """Deletes only within the given institute (tenant isolation); sessions cascade."""
        with self._lock:
            cur = self._db.execute(
                "DELETE FROM users WHERE id = ? AND institute_id = ?", (user_id, institute_id)
            )
            return cur.rowcount > 0

    # ---------------------------------------------------------------- authentication
    def authenticate(self, identifier: str, password: str) -> User | None:
        """``identifier`` is a username or, if it contains ``@``, an email address."""
        if not plausible_credentials(identifier, password):
            self._verify(self._dummy_hash, "x")  # same cost as a real attempt
            return None
        column = "email" if "@" in identifier else "username"  # fixed names, not input
        rows = self._q(f"SELECT id, password_hash FROM users WHERE {column} = ?", (identifier,))
        stored = rows[0]["password_hash"] if rows else self._dummy_hash
        if not self._verify(stored, password) or not rows:
            return None
        if self._hasher.check_needs_rehash(stored):  # e.g. hashes made with older parameters
            self._x("UPDATE users SET password_hash = ? WHERE id = ?",
                    (self._hasher.hash(password), rows[0]["id"]))  # fmt: skip
        return self.user_by_id(rows[0]["id"])

    def _lookup(self, identifier: str) -> sqlite3.Row | None:
        """The user row for a username or email (no password check), or None."""
        if not plausible_credentials(identifier, ""):
            return None
        column = "email" if "@" in identifier else "username"  # fixed names, not input
        rows = self._q(f"SELECT id, auth_epoch FROM users WHERE {column} = ?", (identifier,))
        return rows[0] if rows else None

    def sign_in_subject(self, identifier: str) -> str:
        """The rate-limit subject for a sign-in attempt: the account (id plus auth epoch, so a
        password reset starts a fresh budget) or, for unknown identifiers, a hash of the
        lower-cased identifier. Both get the same budgets, so the limiter reveals nothing
        about which usernames exist."""
        row = self._lookup(identifier)
        if row is None:
            return "unk:" + hashlib.sha256(identifier.lower().encode()).hexdigest()
        return f"acct:{row['id']}:{row['auth_epoch']}"

    def user_id_for(self, identifier: str) -> int | None:
        row = self._lookup(identifier.strip().lower())
        return int(row["id"]) if row is not None else None

    def reset_password(self, user_id: int) -> str:
        """Operator reset (``privymed-admin reset-password``), owners included. Sets a random
        temporary password and returns it once; forces a change at next sign-in; ends every
        session; bumps the auth epoch so earlier sign-in failures no longer count; records
        ``password_reset`` in the admin log by user id only."""
        temporary = secrets.token_urlsafe(12)  # 16 characters, 96 random bits
        hashed = self._hasher.hash(temporary)
        with self._transaction() as db:
            row = db.execute("SELECT institute_id FROM users WHERE id = ?", (user_id,)).fetchone()
            if row is None:
                raise AccountError("no such user")
            db.execute("UPDATE users SET password_hash = ?, must_change_password = 1, "
                       "auth_epoch = auth_epoch + 1 WHERE id = ?", (hashed, user_id))  # fmt: skip
            db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
            db.execute("INSERT INTO admin_events (at, institute_id, actor_id, action, target_id) "
                       "VALUES (?, ?, ?, 'password_reset', ?)",
                       (_now(), row["institute_id"], OPERATOR_ACTOR, user_id))  # fmt: skip
        return temporary

    def _verify(self, stored: str, password: str) -> bool:
        try:
            return bool(self._hasher.verify(stored, password))
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    def create_session(self, user: User) -> tuple[str, str]:
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        now = time.time()
        self.purge_sessions()
        self._x(
            "INSERT INTO sessions (token_sha256, user_id, csrf, expires, last_seen) "
            "VALUES (?, ?, ?, ?, ?)",
            (_sha(token), user.id, csrf, now + SESSION_HOURS * 3600, now),
        )
        return token, csrf

    def purge_sessions(self) -> None:
        now = time.time()
        self._x("DELETE FROM sessions WHERE expires < ? OR last_seen < ?",
                (now, now - IDLE_MINUTES * 60))  # fmt: skip

    def session(self, token: str | None) -> tuple[User, str] | None:
        if not token:
            return None
        rows = self._q(
            "SELECT user_id, csrf, expires, last_seen FROM sessions WHERE token_sha256 = ?",
            (_sha(token),),
        )
        if not rows:
            return None
        now = time.time()
        if rows[0]["expires"] < now or rows[0]["last_seen"] < now - IDLE_MINUTES * 60:
            self.end_session(token)
            return None
        if now - rows[0]["last_seen"] > 30:  # sliding idle timeout, at most one write per 30 s
            self._x("UPDATE sessions SET last_seen = ? WHERE token_sha256 = ?", (now, _sha(token)))
        user = self.user_by_id(rows[0]["user_id"])
        return (user, rows[0]["csrf"]) if user else None

    def end_session(self, token: str) -> None:
        self._x("DELETE FROM sessions WHERE token_sha256 = ?", (_sha(token),))

    def change_password(self, user_id: int, current: str, new: str) -> bool:
        """False if ``current`` is wrong. On success clears the forced-change flag and ends
        **all** of the user's sessions; the caller issues a fresh one (plan 002)."""
        rows = self._q("SELECT password_hash FROM users WHERE id = ?", (user_id,))
        stored = rows[0]["password_hash"] if rows else self._dummy_hash
        if len(current) > MAX_PASSWORD or not self._verify(stored, current) or not rows:
            return False
        check_password(new)
        if new == current:
            raise AccountError("the new password must differ from the current one")
        hashed = self._hasher.hash(new)
        with self._transaction() as db:
            db.execute("UPDATE users SET password_hash = ?, must_change_password = 0 "
                       "WHERE id = ?", (hashed, user_id))  # fmt: skip
            db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        return True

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
            raise AccountError("unknown entity type in policy")
        if not set(labels) >= LOCKED_LABELS:
            raise AccountError("PATIENT and STAFF are always redacted and cannot be switched off")
        if policy.mode not in MODES or policy.system not in SYSTEMS:
            raise AccountError("unknown mode or system")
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

    # ---------------------------------------------------------------- applications (plan 002)
    def create_application(self, data: dict[str, Any]) -> tuple[str, str]:
        """Stores a validated application; returns (reference, status token). The token is
        shown once to the applicant and stored only as SHA-256."""
        pending = self._q("SELECT COUNT(*) AS n FROM applications WHERE status = 'submitted'")
        if pending[0]["n"] >= MAX_PENDING_APPLICATIONS:
            raise AccountError("not accepting applications right now; try again later")
        token = secrets.token_urlsafe(24)
        for _ in range(5):
            reference = "APP-" + secrets.token_hex(4).upper()
            try:
                self._x(
                    "INSERT INTO applications (reference, token_sha256, status, data, created) "
                    "VALUES (?, ?, 'submitted', ?, ?)",
                    (reference, _sha(token), json.dumps(data), _now()),
                )
                return reference, token
            except sqlite3.IntegrityError:  # reference collision: draw again
                continue
        raise RuntimeError("could not allocate an application reference")

    def application_status(self, reference: str, token: str) -> str | None:
        """The status, or None unless both the reference and its token match."""
        rows = self._q("SELECT token_sha256, status FROM applications WHERE reference = ?",
                       (reference.strip().upper()[:16],))  # fmt: skip
        if not rows or not same(rows[0]["token_sha256"], _sha(token)):
            return None
        return str(rows[0]["status"])

    def list_applications(self) -> list[dict[str, Any]]:
        rows = self._q("SELECT reference, status, data, created, decided FROM applications "
                       "ORDER BY id DESC")  # fmt: skip
        return [{**dict(r), "data": json.loads(r["data"])} for r in rows]

    def application(self, reference: str) -> dict[str, Any] | None:
        rows = self._q("SELECT reference, status, data, created, decided FROM applications "
                       "WHERE reference = ?", (reference.strip().upper(),))  # fmt: skip
        return {**dict(rows[0]), "data": json.loads(rows[0]["data"])} if rows else None

    def approve_application(
        self, reference: str, username: str | None = None
    ) -> tuple[int, str, str]:
        """Creates the institute, its default policy and its owner (temporary password, forced
        change) and marks the application approved, **in one transaction** (review P002-P1):
        any failure leaves nothing half-made. ``username`` lets the operator replace a requested
        username that is already taken (review P002-S4).
        Returns (institute id, owner username, temporary password)."""
        app = self.application(reference)
        if app is None or app["status"] != "submitted":
            raise AccountError("no submitted application with that reference")
        d = app["data"]
        name = " ".join(d["institution"]["name"].split())
        owner = (username or d["account"]["username"]).strip().lower()
        if not USERNAME.match(owner):
            raise AccountError("username: 3-32 lowercase letters, digits, . _ -")
        email = normalise_email(d["contact"]["email"])
        temporary = secrets.token_urlsafe(12)
        hashed = self._hasher.hash(temporary)  # before taking the lock: hashing is slow
        p, now = Policy(), _now()
        try:
            with self._transaction() as db:
                iid = int(db.execute("INSERT INTO institutes (name, created) VALUES (?, ?)",
                                     (name, now)).lastrowid or 0)  # fmt: skip
                db.execute(
                    "INSERT INTO policies (institute_id, labels, mode, system, indexed, updated)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (iid, json.dumps(p.labels), p.mode, p.system, int(p.indexed), now),
                )
                db.execute(
                    "INSERT INTO users (institute_id, username, email, password_hash, role, "
                    "must_change_password, created) VALUES (?, ?, ?, ?, 'owner', 1, ?)",
                    (iid, owner, email, hashed, now),
                )
                cur = db.execute(
                    "UPDATE applications SET status = 'approved', decided = ?, institute_id = ? "
                    "WHERE reference = ? AND status = 'submitted'",
                    (now, iid, app["reference"]),
                )
                if cur.rowcount != 1:  # decided concurrently by someone else
                    raise AccountError("no submitted application with that reference")
        except sqlite3.IntegrityError as exc:
            what = "institute name" if "institutes" in str(exc) else "username or email"
            raise AccountError(f"{what} unavailable") from None
        return iid, owner, temporary

    def reject_application(self, reference: str) -> None:
        app = self.application(reference)
        if app is None or app["status"] != "submitted":
            raise AccountError("no submitted application with that reference")
        self._x(
            "UPDATE applications SET status = 'rejected', decided = ? "
            "WHERE reference = ? AND status = 'submitted'",
            (_now(), app["reference"]),
        )

    def delete_application(self, reference: str) -> bool:
        with self._lock:
            cur = self._db.execute("DELETE FROM applications WHERE reference = ?",
                                   (reference.strip().upper(),))  # fmt: skip
            return cur.rowcount > 0

    # ---------------------------------------------------------------- logs (no free text)
    def record(
        self,
        user: User,
        system: str,
        mode: str,
        chars: int,
        counts: dict[str, int],
        reviewed: bool = False,
    ) -> None:
        clean = {str(k): int(v) for k, v in counts.items() if k in ALL_LABELS}
        row = (_now(), user.institute_id, user.id, system, mode, int(chars), json.dumps(clean),
               int(reviewed))  # fmt: skip
        self._x(
            "INSERT INTO audit (at, institute_id, user_id, system, mode, chars, counts, reviewed) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            row,
        )

    def admin_event(self, actor: User, action: str, target_id: int | None = None) -> None:
        if action not in ADMIN_ACTIONS:
            raise AccountError("unknown admin action")
        self._x(
            "INSERT INTO admin_events (at, institute_id, actor_id, action, target_id) "
            "VALUES (?, ?, ?, ?, ?)",
            (_now(), actor.institute_id, actor.id, action, target_id),
        )

    def audit(
        self, institute_id: int, user_id: int | None = None, limit: int = 200
    ) -> list[dict[str, Any]]:
        sql = ("SELECT a.at, a.system, a.mode, a.chars, a.counts, a.reviewed, u.username "
               "FROM audit a LEFT JOIN users u ON u.id = a.user_id "
               "WHERE a.institute_id = ?")  # fmt: skip
        args: tuple[Any, ...] = (institute_id,)
        if user_id is not None:
            sql += " AND a.user_id = ?"
            args += (user_id,)
        rows = self._q(sql + " ORDER BY a.id DESC LIMIT ?", (*args, limit))
        return [
            {**dict(r), "counts": json.loads(r["counts"]), "reviewed": bool(r["reviewed"])}
            for r in rows
        ]

    def summary(self, institute_id: int) -> dict[str, Any]:
        """Institute aggregates for the reports permission: totals only, no per-event rows."""
        docs, chars, by_label = 0, 0, dict.fromkeys(ALL_LABELS, 0)
        for r in self._q("SELECT chars, counts FROM audit WHERE institute_id = ?",
                         (institute_id,)):  # fmt: skip
            docs += 1
            chars += int(r["chars"])
            for k, v in json.loads(r["counts"]).items():
                if k in by_label:
                    by_label[k] += int(v)
        return {"documents": docs, "chars": chars, "by_label": by_label}

    def admin_events(self, institute_id: int, limit: int = 200) -> list[dict[str, Any]]:
        rows = self._q(
            "SELECT e.at, e.action, e.target_id, "
            "CASE WHEN e.actor_id = ? THEN 'operator' ELSE u.username END AS actor "
            "FROM admin_events e "
            "LEFT JOIN users u ON u.id = e.actor_id WHERE e.institute_id = ? "
            "ORDER BY e.id DESC LIMIT ?",
            (OPERATOR_ACTOR, institute_id, limit),
        )
        return [dict(r) for r in rows]


@dataclass
class LoginLimiter:
    """Failed attempts, refused with a wait time instead of slept on.

    Three budgets, each counted in a bounded table (``max_keys``, oldest evicted; review
    P001-I3). The *subject* is the account (``AccountStore.sign_in_subject``: user id plus
    its auth epoch, or a hash of an unknown identifier), so a username and its email share
    one budget and unknown identifiers behave exactly like known ones:

    * ``per_key`` failures per subject + address in ``window_s``;
    * ``per_address`` failures per address in ``window_s`` (spraying many accounts);
    * per subject from any address (``account=True``): after ``account_free`` failures in
      ``account_window_s`` each further try waits ``backoff_base_s`` doubling up to
      ``backoff_max_s`` after the latest failure. A growing delay rather than a lock-out, so
      an attacker cannot lock a user out for longer than the cap.

    Keys hold hashes and addresses only, never the identifier text.
    """

    per_key: int = 5
    per_address: int = 30
    window_s: float = 15 * 60
    account_free: int = 10
    account_window_s: float = 60 * 60
    backoff_base_s: float = 30.0
    backoff_max_s: float = 15 * 60
    max_keys: int = 10_000
    clock: Callable[[], float] = time.time
    failures: OrderedDict[str, deque[float]] = field(default_factory=OrderedDict)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def _live(self, key: str, now: float, window: float) -> deque[float] | None:
        q = self.failures.get(key)
        if q is None:
            return None
        while q and q[0] < now - window:
            q.popleft()
        if not q:
            del self.failures[key]
            return None
        return q

    def _count(self, key: str, now: float) -> int:
        q = self._live(key, now, self.window_s)
        return len(q) if q else 0

    @staticmethod
    def _key(subject: str, address: str) -> str:
        """The same bounded key in every method (review P002-S1: a key truncated in one place
        and not another let long email addresses escape the per-account limit)."""
        return "u:" + hashlib.sha256(subject.encode()).hexdigest()[:32] + "|" + address

    @staticmethod
    def _account_key(subject: str) -> str:
        return "c:" + hashlib.sha256(subject.encode()).hexdigest()[:32]

    def _wait_window(self, key: str, limit: int, now: float) -> float:
        q = self._live(key, now, self.window_s)
        if not q or len(q) < limit:
            return 0.0
        return q[len(q) - limit] + self.window_s - now  # until enough failures age out

    def _wait_account(self, subject: str, now: float) -> float:
        q = self._live(self._account_key(subject), now, self.account_window_s)
        if not q or len(q) < self.account_free:
            return 0.0
        doublings = len(q) - self.account_free
        backoff = min(self.backoff_base_s * float(2**doublings), self.backoff_max_s)
        return max(0.0, float(q[-1]) + backoff - now)

    def retry_after(self, subject: str, address: str, account: bool = False) -> float:
        """Seconds to wait before the next attempt; 0 means try now."""
        now = self.clock()
        with self.lock:
            waits = [
                self._wait_window(self._key(subject, address), self.per_key, now),
                self._wait_window(f"a:{address}", self.per_address, now),
            ]
            if account:
                waits.append(self._wait_account(subject, now))
        return max(waits)

    def blocked(self, subject: str, address: str) -> bool:
        return self.retry_after(subject, address) > 0

    def failed(self, subject: str, address: str, account: bool = False) -> None:
        with self.lock:
            keys = [self._key(subject, address), f"a:{address}"]
            if account:
                keys.append(self._account_key(subject))
            self._record(keys)

    def _record(self, keys: list[str]) -> None:
        now = self.clock()
        for key in keys:
            self.failures.setdefault(key, deque()).append(now)
            self.failures.move_to_end(key)
        while len(self.failures) > self.max_keys:
            self.failures.popitem(last=False)

    def take(self, address: str) -> bool:
        """Counts one event for ``address`` unless its budget is spent (check and record under
        one lock, review P002-P6). Used for submissions, which count whether or not they fail."""
        with self.lock:
            if self._count(f"a:{address}", self.clock()) >= self.per_address:
                return False
            self._record([self._key("", address), f"a:{address}"])
            return True

    def succeeded(self, subject: str, address: str) -> None:
        with self.lock:
            self.failures.pop(self._key(subject, address), None)
            self.failures.pop(self._account_key(subject), None)


def check_password(password: str) -> None:
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise AccountError(f"password must be {MIN_PASSWORD}-{MAX_PASSWORD} characters")
    try:
        password.encode("utf-8")
    except UnicodeEncodeError:
        raise AccountError("password contains invalid characters") from None


def same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())

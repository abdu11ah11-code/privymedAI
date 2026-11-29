"""Account endpoints for the server app (plan 001): sign-in, sessions, institute admin.

Mounted by ``privymed.api.app``. The database path is ``PRIVYMED_DB`` (default
``data/app/privymed.db``, git-ignored). Accounts are created with ``privymed-admin``.
Threat model and accepted risks: docs/THREAT_MODEL.md.

Endpoints (all under /api):
  POST   /auth/login              {username, password} -> session cookie + CSRF token
  POST   /auth/logout
  GET    /me                      the signed-in user, their institute's policy, CSRF token
  GET    /me/activity             the user's own redactions (counts only)
  GET    /institute/policy        (admin)
  PUT    /institute/policy        (admin) labels / mode / system / indexed
  GET    /institute/users         (admin)
  POST   /institute/users         (admin) {username, password, role}
  DELETE /institute/users/{id}    (admin; not yourself)
  GET    /institute/audit         (admin; redactions, counts only)
  GET    /institute/admin-events  (admin; policy and user changes)

State-changing requests from a signed-in session need the ``X-CSRF-Token`` header.
Passwords, tokens, usernames of failed sign-ins and request bodies are never logged.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from privymed.api.accounts import (
    SESSION_HOURS,
    AccountError,
    AccountStore,
    LoginLimiter,
    Policy,
    User,
    same,
)
from privymed.config import find_repo_root
from privymed.logging_utils import get_logger

log = get_logger(__name__)
COOKIE = "privymed_session"
router = APIRouter(prefix="/api")
_store: AccountStore | None = None
_store_lock = threading.Lock()
limiter = LoginLimiter()
# Review P001-I2: password hashing is deliberately expensive; at most this many sign-in
# attempts are verified at once, others get 503 instead of queueing unbounded work.
_login_slots = threading.BoundedSemaphore(int(os.environ.get("PRIVYMED_LOGIN_CONCURRENT", "2")))
LOGIN_WAIT_S = 5.0


def store() -> AccountStore:
    global _store
    if _store is None:
        with _store_lock:
            if _store is None:
                default = str(find_repo_root() / "data/app/privymed.db")
                _store = AccountStore(Path(os.environ.get("PRIVYMED_DB") or default))
    return _store


def set_store(s: AccountStore | None) -> None:
    """Tests and the admin CLI use an explicit store."""
    global _store
    _store = s


def session_of(request: Request) -> tuple[User, str] | None:
    return store().session(request.cookies.get(COOKIE))


def stale_cookie(request: Request) -> bool:
    """A session cookie is present but no longer valid (expired, revoked, user deleted)."""
    return bool(request.cookies.get(COOKIE)) and session_of(request) is None


def check_csrf(request: Request, csrf: str) -> None:
    if not same(request.headers.get("x-csrf-token", ""), csrf):
        raise HTTPException(403, "missing or invalid CSRF token")


def signed_in(request: Request) -> User:
    sess = session_of(request)
    if sess is None:
        raise HTTPException(401, "sign in required")
    user, csrf = sess
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        check_csrf(request, csrf)
    return user


def admin(user: User = Depends(signed_in)) -> User:  # noqa: B008
    if user.role != "admin":
        raise HTTPException(403, "institute admin only")
    return user


class Login(BaseModel):
    username: str
    password: str


class PolicyIn(BaseModel):
    labels: list[str]
    mode: str
    system: str
    indexed: bool


class NewUser(BaseModel):
    username: str
    password: str
    role: str = "user"


def _me(user: User, csrf: str) -> dict[str, Any]:
    return {
        "user": {"id": user.id, "username": user.username, "role": user.role},
        "institute": {"id": user.institute_id, "name": user.institute},
        "policy": store().get_policy(user.institute_id).to_dict(),
        "csrf": csrf,
    }


@router.post("/auth/login")
def login(body: Login, request: Request, response: Response) -> dict[str, Any]:
    address = request.client.host if request.client else "-"
    username = body.username.strip().lower()[:64]
    if limiter.blocked(username, address):
        raise HTTPException(429, "too many failed sign-ins; try again in 15 minutes")
    if not _login_slots.acquire(timeout=LOGIN_WAIT_S):
        raise HTTPException(503, "sign-in busy, please retry")
    try:
        user = store().authenticate(username, body.password)
    finally:
        _login_slots.release()
    if user is None:
        limiter.failed(username, address)
        log.info("sign-in failed")  # no username: it may be a mistyped password
        raise HTTPException(401, "wrong username or password")
    limiter.succeeded(username, address)
    old = request.cookies.get(COOKIE)
    if old:  # review P001-M2: a new sign-in ends this browser's previous session
        store().end_session(old)
    token, csrf = store().create_session(user)
    response.set_cookie(
        COOKIE,
        token,
        max_age=SESSION_HOURS * 3600,
        httponly=True,
        samesite="strict",
        secure=os.environ.get("PRIVYMED_SECURE_COOKIES", "0") == "1",
        path="/api",
    )
    log.info("sign-in user_id=%d role=%s", user.id, user.role)
    return _me(user, csrf)


@router.post("/auth/logout")
def logout(request: Request, response: Response) -> dict[str, bool]:
    token = request.cookies.get(COOKIE)
    sess = store().session(token)
    if sess is not None and token:
        check_csrf(request, sess[1])
        store().end_session(token)
    response.delete_cookie(COOKIE, path="/api")
    return {"ok": True}


@router.get("/me")
def me(request: Request, response: Response) -> dict[str, Any]:
    sess = session_of(request)
    if sess is None:
        if request.cookies.get(COOKIE):
            response.delete_cookie(COOKIE, path="/api")
        raise HTTPException(401, "not signed in")
    return _me(*sess)


@router.get("/me/activity")
def my_activity(user: User = Depends(signed_in)) -> list[dict[str, Any]]:  # noqa: B008
    return store().audit(user.institute_id, user_id=user.id, limit=50)


@router.get("/institute/policy")
def get_policy(user: User = Depends(admin)) -> dict[str, Any]:  # noqa: B008
    return store().get_policy(user.institute_id).to_dict()


@router.put("/institute/policy")
def put_policy(body: PolicyIn, user: User = Depends(admin)) -> dict[str, Any]:  # noqa: B008
    try:
        policy = Policy(tuple(body.labels), body.mode, body.system, body.indexed)
        saved = store().set_policy(user.institute_id, policy, by=user.id)
    except AccountError as exc:
        raise HTTPException(422, str(exc)) from None
    store().admin_event(user, "policy_updated")
    log.info("policy updated institute_id=%d by user_id=%d", user.institute_id, user.id)
    return saved.to_dict()


@router.get("/institute/users")
def list_users(user: User = Depends(admin)) -> list[dict[str, Any]]:  # noqa: B008
    return store().list_users(user.institute_id)


@router.post("/institute/users")
def add_user(body: NewUser, user: User = Depends(admin)) -> dict[str, Any]:  # noqa: B008
    try:
        username = body.username.strip().lower()
        uid = store().create_user(user.institute_id, username, body.password, body.role)
    except AccountError as exc:
        raise HTTPException(422, str(exc)) from None
    store().admin_event(user, "user_created", uid)
    log.info("user created user_id=%d by user_id=%d", uid, user.id)
    return {"id": uid}


@router.delete("/institute/users/{user_id}")
def remove_user(user_id: int, user: User = Depends(admin)) -> dict[str, bool]:  # noqa: B008
    if user_id == user.id:
        raise HTTPException(422, "you cannot delete your own account")
    if not store().delete_user(user.institute_id, user_id):
        raise HTTPException(404, "no such user in your institute")
    store().admin_event(user, "user_deleted", user_id)
    return {"ok": True}


@router.get("/institute/audit")
def institute_audit(user: User = Depends(admin)) -> list[dict[str, Any]]:  # noqa: B008
    return store().audit(user.institute_id)


@router.get("/institute/admin-events")
def institute_admin_events(user: User = Depends(admin)) -> list[dict[str, Any]]:  # noqa: B008
    return store().admin_events(user.institute_id)

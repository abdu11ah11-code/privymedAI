"""Account endpoints for the server app (plans 001 and 002): sign-in, sessions, institute
administration and institutional applications.

Mounted by ``privymed.api.app``. The database path is ``PRIVYMED_DB`` (default
``data/app/privymed.db``, git-ignored). Accounts are created with ``privymed-admin``, by an
institute admin, or by the operator approving an application.
Threat model and accepted risks: docs/THREAT_MODEL.md.

Endpoints (all under /api). Access is by permission (``accounts.PERMISSIONS``), not role name:
  POST   /auth/login              {username, password}; ``username`` may be an email
  POST   /auth/logout
  POST   /auth/password           {current, new}; ends all sessions, issues a fresh one
  GET    /me                      the signed-in user, permissions, policy, CSRF token
  GET    /me/activity             the user's own redactions (counts only)
  GET    /institute/summary       (view_reports) institute totals, counts only
  GET    /institute/policy        (manage_policy)
  PUT    /institute/policy        (manage_policy) labels / mode / system / indexed
  GET    /institute/users         (manage_users)
  POST   /institute/users         (manage_users; admins need manage_admins) {username, ...}
  DELETE /institute/users/{id}    (manage_users; admins need manage_admins; never an owner)
  GET    /institute/audit         (view_audit; redactions, counts only)
  GET    /institute/admin-events  (view_audit; policy and user changes)
  POST   /applications            public: an institutional application -> reference + token
  POST   /applications/status     public: {reference, token} -> status

State-changing requests from a signed-in session need the ``X-CSRF-Token`` header. While an
account must change its password, everything except /me, /auth/logout and /auth/password
answers 403. Passwords, tokens, emails, identifiers of failed sign-ins, application contents
and request bodies are never logged.
"""

from __future__ import annotations

import math
import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    StrictBool,
    StringConstraints,
    field_validator,
)

from privymed.api.accounts import (
    PERMISSIONS,
    ROLES,
    SESSION_HOURS,
    USERNAME,
    AccountError,
    AccountStore,
    LoginLimiter,
    Policy,
    User,
    normalise_email,
    same,
)
from privymed.api.library import uploads_enabled
from privymed.config import find_repo_root
from privymed.logging_utils import get_logger

log = get_logger(__name__)
COOKIE = "privymed_session"
router = APIRouter(prefix="/api")
_store: AccountStore | None = None
_store_lock = threading.Lock()
limiter = LoginLimiter()
# Plan 002: applications are public, so submissions (not failures) are counted per address
# (``take``); status look-ups count only failed ones. ``per_key`` is unused for both.
apply_limiter = LoginLimiter(per_key=10**9, per_address=5, window_s=3600)
status_limiter = LoginLimiter(per_key=10**9, per_address=30)
# Review P001-I2: password hashing is deliberately expensive; at most this many sign-in
# attempts are verified at once, others get 503 instead of queueing unbounded work.
_login_slots = threading.BoundedSemaphore(int(os.environ.get("PRIVYMED_LOGIN_CONCURRENT", "2")))
LOGIN_WAIT_S = 5.0
PASSWORD_PENDING = "password change required"
MAX_IDENTIFIER = 254  # the longest email address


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


_xff_warned = False
_xff_lock = threading.Lock()


def _address(request: Request) -> str:
    """The client address used by the rate limits. Behind a reverse proxy it is the real client
    only when PRIVYMED_FORWARDED_ALLOW_IPS names the proxy; otherwise every user shares the
    proxy's address (and its per-address budget), so the first such request logs a warning."""
    global _xff_warned
    forwarded_unset = not os.environ.get("PRIVYMED_FORWARDED_ALLOW_IPS")
    if not _xff_warned and forwarded_unset and "x-forwarded-for" in request.headers:
        with _xff_lock:
            if not _xff_warned:
                _xff_warned = True
                log.warning(
                    "X-Forwarded-For received but PRIVYMED_FORWARDED_ALLOW_IPS is unset: only "
                    "127.0.0.1 is trusted as a proxy, so sign-in limits may count every user "
                    "under the proxy's address; set it to your proxy's address"
                )
    return request.client.host if request.client else "-"


def _too_many(wait: float, what: str) -> HTTPException:
    """429 with Retry-After (whole seconds, at least 1); the request is refused, never slept on."""
    seconds = max(1, math.ceil(wait))
    minutes = max(1, math.ceil(seconds / 60))
    unit = "minute" if minutes == 1 else "minutes"
    return HTTPException(
        429, f"{what}; try again in {minutes} {unit}", headers={"Retry-After": str(seconds)}
    )


def any_session(request: Request) -> User:
    """Signed in, CSRF-checked, possibly still owing a password change."""
    sess = session_of(request)
    if sess is None:
        raise HTTPException(401, "sign in required")
    user, csrf = sess
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        check_csrf(request, csrf)
    return user


def signed_in(request: Request) -> User:
    user = any_session(request)
    if user.must_change_password:
        raise HTTPException(403, PASSWORD_PENDING)
    return user


def requires(permission: str) -> Callable[..., User]:
    if permission not in PERMISSIONS:
        raise ValueError(permission)

    def dependency(user: User = Depends(signed_in)) -> User:  # noqa: B008
        if not user.can(permission):
            raise HTTPException(403, "your role does not allow this")
        return user

    return dependency


class Login(BaseModel):
    username: str  # a username or an email address
    password: str


class PasswordChange(BaseModel):
    current: str
    new: str


class PolicyIn(BaseModel):
    labels: list[str]
    mode: str
    system: str
    indexed: bool


class NewUser(BaseModel):
    username: str
    password: str
    role: str = "researcher"
    email: str | None = None


def _me(user: User, csrf: str) -> dict[str, Any]:
    return {
        "user": {
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "role": user.role,
            "must_change_password": user.must_change_password,
            "permissions": user.permissions,
        },
        "institute": {"id": user.institute_id, "name": user.institute},
        "policy": store().get_policy(user.institute_id).to_dict(),
        "csrf": csrf,
        "uploads": uploads_enabled(),
    }


def _issue_session(request: Request, response: Response, user: User) -> str:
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
    return csrf


@router.post("/auth/login")
def login(body: Login, request: Request, response: Response) -> dict[str, Any]:
    address = _address(request)
    identifier = body.username.strip().lower()[:MAX_IDENTIFIER]
    # One budget per account (username and email alike), or per hashed unknown identifier.
    subject = store().sign_in_subject(identifier)
    wait = limiter.retry_after(subject, address, account=True)
    if wait > 0:
        raise _too_many(wait, "too many failed sign-ins")
    if not _login_slots.acquire(timeout=LOGIN_WAIT_S):
        raise HTTPException(503, "sign-in busy, please retry")
    try:
        user = store().authenticate(identifier, body.password)
    finally:
        _login_slots.release()
    if user is None:
        limiter.failed(subject, address, account=True)
        log.info("sign-in failed")  # no identifier: it may be a mistyped password
        raise HTTPException(401, "wrong username, email or password")
    limiter.succeeded(subject, address)
    csrf = _issue_session(request, response, user)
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


@router.post("/auth/password")
def change_password(
    body: PasswordChange,
    request: Request,
    response: Response,
    user: User = Depends(any_session),  # noqa: B008
) -> dict[str, Any]:
    address, key = _address(request), f"#password:{user.id}"
    wait = limiter.retry_after(key, address)
    if wait > 0:
        raise _too_many(wait, "too many wrong passwords")
    if not _login_slots.acquire(timeout=LOGIN_WAIT_S):
        raise HTTPException(503, "busy, please retry")
    try:
        changed = store().change_password(user.id, body.current, body.new)
    except AccountError as exc:
        raise HTTPException(422, str(exc)) from None
    finally:
        _login_slots.release()
    if not changed:
        limiter.failed(key, address)
        raise HTTPException(403, "current password is wrong")
    limiter.succeeded(key, address)
    fresh = store().user_by_id(user.id)
    if fresh is None:  # deleted while changing the password
        raise HTTPException(401, "sign in required")
    csrf = _issue_session(request, response, fresh)  # all old sessions were ended
    log.info("password changed user_id=%d", user.id)
    return _me(fresh, csrf)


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


@router.get("/institute/summary")
def institute_summary(user: User = Depends(requires("view_reports"))) -> dict[str, Any]:  # noqa: B008
    return store().summary(user.institute_id)


@router.get("/institute/policy")
def get_policy(user: User = Depends(requires("manage_policy"))) -> dict[str, Any]:  # noqa: B008
    return store().get_policy(user.institute_id).to_dict()


@router.put("/institute/policy")
def put_policy(
    body: PolicyIn,
    user: User = Depends(requires("manage_policy")),  # noqa: B008
) -> dict[str, Any]:
    try:
        policy = Policy(tuple(body.labels), body.mode, body.system, body.indexed)
        saved = store().set_policy(user.institute_id, policy, by=user.id)
    except AccountError as exc:
        raise HTTPException(422, str(exc)) from None
    store().admin_event(user, "policy_updated")
    log.info("policy updated institute_id=%d by user_id=%d", user.institute_id, user.id)
    return saved.to_dict()


@router.get("/institute/users")
def list_users(user: User = Depends(requires("manage_users"))) -> list[dict[str, Any]]:  # noqa: B008
    return store().list_users(user.institute_id)


def _may_manage(user: User, role: str) -> None:
    """Owners are never created or deleted through the API; admins only by the owner."""
    if role == "owner":
        raise HTTPException(403, "the institute owner cannot be created or removed here")
    if role == "admin" and not user.can("manage_admins"):
        raise HTTPException(403, "only the institute owner manages administrators")


@router.post("/institute/users")
def add_user(
    body: NewUser,
    user: User = Depends(requires("manage_users")),  # noqa: B008
) -> dict[str, Any]:
    if body.role not in ROLES:
        raise HTTPException(422, "role must be one of: " + ", ".join(ROLES))
    _may_manage(user, body.role)
    try:
        username = body.username.strip().lower()
        uid = store().create_user(
            user.institute_id,
            username,
            body.password,
            body.role,
            email=body.email,
            must_change_password=True,  # plan 002: the admin chose this password
        )
    except AccountError as exc:
        raise HTTPException(422, str(exc)) from None
    store().admin_event(user, "user_created", uid)
    log.info("user created user_id=%d role=%s by user_id=%d", uid, body.role, user.id)
    return {"id": uid}


@router.delete("/institute/users/{user_id}")
def remove_user(
    user_id: int,
    user: User = Depends(requires("manage_users")),  # noqa: B008
) -> dict[str, bool]:
    if user_id == user.id:
        raise HTTPException(422, "you cannot delete your own account")
    role = store().role_of(user.institute_id, user_id)
    if role is None:
        raise HTTPException(404, "no such user in your institute")
    _may_manage(user, role)
    store().delete_user(user.institute_id, user_id)
    store().admin_event(user, "user_deleted", user_id)
    return {"ok": True}


@router.get("/institute/audit")
def institute_audit(user: User = Depends(requires("view_audit"))) -> list[dict[str, Any]]:  # noqa: B008
    return store().audit(user.institute_id)


@router.get("/institute/admin-events")
def institute_admin_events(
    user: User = Depends(requires("view_audit")),  # noqa: B008
) -> list[dict[str, Any]]:
    return store().admin_events(user.institute_id)


# ------------------------------------------------------------------ applications (plan 002)
Text80 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Institution(_Strict):
    name: Text80
    kind: Literal["hospital", "clinic", "research", "university", "other"]
    country: Text80
    city: Text80


class Contact(_Strict):
    full_name: Text80
    job_title: Text80
    email: Annotated[str, StringConstraints(max_length=254)]
    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=32,
                                            pattern=r"^[0-9+()\- ]*$")] = ""  # fmt: skip

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        email = normalise_email(v)  # AccountError is a ValueError: a normal 422
        if email is None:
            raise ValueError("email is required")
        return email


class IntendedUse(_Strict):
    purpose: Literal["research", "teaching", "evaluation", "pilot"]
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=20,
                                                  max_length=1000)]  # fmt: skip
    expected_users: Literal["1-5", "6-20", "21-100", "100+"]


# Review P002-P3: declarations must be JSON ``true``; lax mode would also accept 1 or 1.0.
def _must_be_true(v: bool) -> bool:
    if v is not True:
        raise ValueError("this declaration is required")
    return v


Declared = Annotated[StrictBool, AfterValidator(_must_be_true)]


class DataDeclaration(_Strict):
    data_kind: Literal["synthetic", "approved_test"]
    no_real_patient_data: Declared


class OwnerAccount(_Strict):
    username: str

    @field_validator("username")
    @classmethod
    def _username(cls, v: str) -> str:
        v = v.strip().lower()
        if not USERNAME.match(v):
            raise ValueError("username: 3-32 lowercase letters, digits, . _ -")
        return v


class Declarations(_Strict):
    information_accurate: Declared
    research_prototype_understood: Declared


class ApplicationIn(_Strict):
    institution: Institution
    contact: Contact
    use: IntendedUse
    data: DataDeclaration
    account: OwnerAccount
    declarations: Declarations


class StatusQuery(BaseModel):
    reference: Annotated[str, StringConstraints(max_length=32)]
    token: Annotated[str, StringConstraints(max_length=128)]


@router.post("/applications", status_code=201)
def submit_application(body: ApplicationIn, request: Request) -> dict[str, str]:
    address = _address(request)
    if not apply_limiter.take(address):
        raise HTTPException(429, "too many applications from this address; try again later")
    try:
        reference, token = store().create_application(body.model_dump())
    except AccountError as exc:  # too many pending applications
        raise HTTPException(503, str(exc)) from None
    log.info("application submitted")  # no reference: it pairs with the applicant's contact
    return {"reference": reference, "token": token, "status": "submitted"}


@router.post("/applications/status")
def application_status(body: StatusQuery, request: Request) -> dict[str, str]:
    address = _address(request)
    if status_limiter.blocked("", address):
        raise HTTPException(429, "too many failed look-ups; try again in 15 minutes")
    status = store().application_status(body.reference, body.token)
    if status is None:
        status_limiter.failed("", address)
        raise HTTPException(404, "no application matches that reference and token")
    return {"status": status}

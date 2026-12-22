"""PrivyMed web API (Milestone 10).

Run: ``uv run privymed-serve`` (127.0.0.1:8000). Environment: ``PRIVYMED_HOST``,
``PRIVYMED_PORT``, ``PRIVYMED_THREADS`` (ONNX Runtime threads), ``PRIVYMED_MAX_CONCURRENT``
(detections at once, default 2), ``PRIVYMED_WARMUP`` (default 1).

Endpoints:
  GET  /api/health    liveness, which systems are available / loaded
  GET  /api/systems   detection systems and redaction modes the UI can offer
  GET  /api/examples  hand-written synthetic example notes
  POST /api/redact    detect + redact one text
  POST /api/extract   text of one Word or PDF file (signed-in users; nothing is stored)

Privacy design (CLAUDE.md rule 4; Milestone 10 gate "no input logging"):
* ``PrivacyGuard`` is the outermost layer inside Starlette's error middleware. It catches
  every exception, logs only its class and answers a generic 500, so no traceback (whose
  message may contain request text) ever reaches uvicorn's error log (review M10-C1);
* it counts request-body bytes as they arrive, so chunked uploads cannot bypass the size
  limit (review M10-I1), and it adds the security headers to every response, errors included;
* it writes its own access log — method, path without query string, status, duration —
  and uvicorn's access log is off;
* validation errors return location, type and message only (FastAPI's default handler
  would return the submitted value); lone surrogates are rejected before processing;
* API responses carry ``Cache-Control: no-store``; the page uses no cookies or storage.

Research prototype for synthetic text — not a certified de-identification tool.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import threading
import time
from collections.abc import AsyncIterator, Awaitable, Callable, MutableMapping, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from privymed.api.accounts import User
from privymed.api.examples import EXAMPLES
from privymed.api.library import MAX_FILE_BYTES
from privymed.config import find_repo_root
from privymed.detectors.base import Detector
from privymed.documents import DocumentError, extract
from privymed.logging_utils import get_logger
from privymed.redaction import Mode, Redactor
from privymed.release import MODEL_VERSION, MODEL_VERSION_V1, RELEASE
from privymed.schema import (
    OFF_BY_DEFAULT,
    V1_TYPES,
    EntityType,
    Span,
    validate_spans_against_text,
)

log = get_logger(__name__)

MAX_CHARS = 10_000  # per request; review M10-I2: ~3-4 s of CPU for the hybrid at this size
MAX_REVIEWED_SPANS = 1_000  # plan 004; a 10,000-character note rarely has 300 entities
MAX_BODY_BYTES = 4 * MAX_CHARS + 4_096 + 64 * MAX_REVIEWED_SPANS  # text, JSON, reviewed spans
UPLOAD_BODY_BYTES = MAX_FILE_BYTES  # plan 005: one dataset file
DISCLAIMER = (
    "Research prototype for SYNTHETIC clinical-style text. Do not enter real patient "
    "data. Not a certified de-identification tool; no regulatory compliance is claimed."
)
SECURITY_HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (
        b"content-security-policy",
        b"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        b"object-src 'none'; base-uri 'none'; form-action 'self'; "
        b"frame-ancestors 'self' https://huggingface.co https://*.hf.space",
    ),
]
SystemName = Literal["hybrid", "hybrid_v1", "onnx", "regex"]
# Institute deployments: refuse anonymous redaction so the policy and the audit cannot be
# bypassed by simply not signing in (review P001-I4). Off for the public demo.
REQUIRE_LOGIN = os.environ.get("PRIVYMED_REQUIRE_LOGIN", "0") == "1"
DEFAULT_SYSTEM: SystemName = "hybrid"

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]


# ------------------------------------------------------------------ detectors
def _threads() -> int | None:
    value = os.environ.get("PRIVYMED_THREADS")
    return int(value) if value else None


def _onnx_dir(kind: str) -> Path:
    """ONNX export used by a system: hybrid -> the hybrid checkpoint's, onnx -> primary's."""
    from privymed.detectors.transformer import selected_checkpoint

    return Path("models/onnx") / selected_checkpoint(kind).name


_onnx_sessions: dict[Path, Any] = {}


def _shared_onnx(model_dir: Path) -> Any:
    """One fp32 session per export, shared by hybrid and onnx (review M10-M6: ~0.5 GB each)."""
    from privymed.onnx.runtime import OnnxDetector

    if model_dir not in _onnx_sessions:
        _onnx_sessions[model_dir] = OnnxDetector(
            model_dir, "fp32", threads=_threads(), batch_size=1
        )
    return _onnx_sessions[model_dir]


def _make_hybrid() -> Detector:
    """Model v2.0: OpenMed PII Small (19 types) in the v2 hybrid (owner decision 2026-12-18)."""
    from privymed.hybrid.fusion import HybridDetector

    model = _shared_onnx(_onnx_dir("hybrid_v2"))
    return HybridDetector(backend="onnx", model=model, batch_size=1, v2=True)


def _make_hybrid_v1() -> Detector:
    """Model v1.2: RoBERTa hybrid, 9 types (kept available)."""
    from privymed.hybrid.fusion import HybridDetector

    return HybridDetector(backend="onnx", model=_shared_onnx(_onnx_dir("hybrid")), batch_size=1)


def _make_onnx() -> Detector:
    return _shared_onnx(_onnx_dir("primary"))  # type: ignore[no-any-return]


def _make_regex() -> Detector:
    from privymed.detectors.regex import RegexDetector

    return RegexDetector()


SYSTEMS: dict[str, dict[str, Any]] = {
    "hybrid": {
        "label": "Hybrid v2.0 (OpenMed PII + rules, 19 types)",
        "description": "OpenMed PII Small fine-tuned on synthetic data (ONNX), refined by rules "
        "(model v2.0, 19 types). Held-out synthetic eval-v2 (E-020, before rule H): strict F1 "
        "0.976; 74 of 260,883 identifier characters of the default-redacted types missed.",
        "factory": _make_hybrid,
        "model": "hybrid_v2",
        "model_version": MODEL_VERSION,
    },
    "hybrid_v1": {
        "label": "Hybrid v1.2 (RoBERTa + rules, 9 types)",
        "description": "Fine-tuned RoBERTa (ONNX) refined by six rules (model v1.2, 9 types). "
        "Dev result (E-015): strict F1 0.996; 7 of 105,050 gold PII characters missed. No "
        "test-set result.",
        "factory": _make_hybrid_v1,
        "model": "hybrid",
        "model_version": MODEL_VERSION_V1,
    },
    "onnx": {
        "label": "RoBERTa only",
        "description": "Fine-tuned RoBERTa token classifier (ONNX fp32), no rules. Dev result "
        "(E-009): strict F1 0.984; 13 of 105,050 gold PII characters missed.",
        "factory": _make_onnx,
        "model": "primary",
        "model_version": MODEL_VERSION_V1,
    },
    "regex": {
        "label": "Regex rules",
        "description": "Hand-written patterns and cues: fast, weaker on names. Dev result "
        "(E-001): strict F1 0.980.",
        "factory": _make_regex,
        "model": None,
        "model_version": MODEL_VERSION_V1,
    },
}
_detectors: dict[str, Detector] = {}
_failed: set[str] = set()  # systems whose model failed to load at start-up
_lock = threading.Lock()
_slots = threading.BoundedSemaphore(int(os.environ.get("PRIVYMED_MAX_CONCURRENT", "2")))
QUEUE_TIMEOUT_S = float(os.environ.get("PRIVYMED_QUEUE_TIMEOUT", "20"))


def available(name: str) -> bool:
    kind = SYSTEMS[name]["model"]
    if name in _failed:
        return False
    return kind is None or (find_repo_root() / _onnx_dir(kind) / "model.fp32.onnx").is_file()


def resolve_system(name: str) -> str:
    """Review P3-5: where model v2.0 is not installed (the Docker image ships v1.2 only), the
    default "hybrid" is served by "hybrid_v1" instead of failing; the result names it."""
    if name == "hybrid" and not available("hybrid") and available("hybrid_v1"):
        return "hybrid_v1"
    return name


def policy_labels(labels: Sequence[str], system: str) -> set[str]:
    """Review P3-1: a policy saved before the v2 types existed holds only v1 types. Under model
    v2.0 it would leave the new types visible (a NICOP number, now GOV_ID instead of CNIC; an
    IBAN). Such a legacy policy also redacts the v2 types that are on by default."""
    allowed = set(labels)
    if SYSTEMS[system]["model_version"] == MODEL_VERSION and allowed <= {t.value for t in V1_TYPES}:
        allowed |= {t.value for t in EntityType if t not in OFF_BY_DEFAULT}
    return allowed


def get_detector(name: str) -> Detector:
    if name not in _detectors:
        with _lock:
            if name not in _detectors:
                if not available(name):
                    raise HTTPException(503, f"system {name!r} is not available (no model)")
                _detectors[name] = SYSTEMS[name]["factory"]()
    return _detectors[name]


# ------------------------------------------------------------------ privacy guard
class BodyTooLarge(HTTPException):
    def __init__(self) -> None:
        super().__init__(413, "request body too large")


_UPLOAD_PATH = re.compile(r"^/api/(?:library/datasets/\d+/files|extract)$")


class PrivacyGuard:
    """Pure ASGI middleware: body limit, security headers, exception firewall, access log."""

    def __init__(self, app: Callable[[Scope, Receive, Send], Awaitable[None]]) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        t0 = time.perf_counter()
        state = {"started": False, "status": 0}
        path = scope.get("path", "")

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                state["started"], state["status"] = True, message["status"]
                names = {k for k, _ in SECURITY_HEADERS}
                if path.startswith("/api/"):
                    names.add(b"cache-control")
                headers = [(k, v) for k, v in message.get("headers", []) if k not in names]
                headers += SECURITY_HEADERS
                if path.startswith("/api/"):
                    headers.append((b"cache-control", b"no-store"))
                message["headers"] = headers
            await send(message)

        received = 0
        # Only file uploads (plan 005, /api/extract) may send a body larger than a redaction.
        upload = scope.get("method") == "POST" and _UPLOAD_PATH.match(path) is not None
        limit = UPLOAD_BODY_BYTES if upload else MAX_BODY_BYTES

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise BodyTooLarge  # FastAPI re-raises HTTPException from body parsing
            return message

        try:
            length = dict(scope.get("headers", [])).get(b"content-length")
            if length is not None and (not length.isdigit() or int(length) > limit):
                await _send_json(send_with_headers, 413, "request body too large")
            else:
                await self.app(scope, limited_receive, send_with_headers)
        except BodyTooLarge:
            if not state["started"]:
                await _send_json(send_with_headers, 413, "request body too large")
        except Exception as exc:  # the firewall: nothing below may reach uvicorn's logger
            log.error("unhandled %s while serving a request", type(exc).__name__)
            if not state["started"]:
                await _send_json(send_with_headers, 500, "internal error")
        finally:
            log.info(
                "%s %s %s %.0fms",
                scope.get("method", "-"),
                path,  # path only: the query string is never logged
                state["status"] or "-",
                (time.perf_counter() - t0) * 1000,
            )


async def _send_json(send: Send, status: int, detail: str) -> None:
    body = json.dumps({"detail": detail}).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"),
                            (b"content-length", str(len(body)).encode())]})  # fmt: skip
    await send({"type": "http.response.body", "body": body})


# ------------------------------------------------------------------ schemas
class SpanIn(BaseModel):
    start: int  # code points, like SpanOut
    end: int
    label: str


class RedactRequest(BaseModel):
    text: str
    system: SystemName = DEFAULT_SYSTEM
    mode: Mode = Mode.LABEL
    indexed: bool = False
    # Plan 004: spans reviewed and corrected by the user; when given, detection is skipped.
    spans: list[SpanIn] | None = Field(default=None, max_length=MAX_REVIEWED_SPANS)


class SpanOut(BaseModel):
    start: int  # Python code-point offsets into the submitted text
    end: int
    label: str
    score: float


class ReplacementOut(BaseModel):
    start: int
    end: int
    new_start: int
    new_end: int
    label: str
    method: str


class RedactResponse(BaseModel):
    system: str
    mode: str
    indexed: bool
    spans: list[SpanOut]
    redacted_text: str
    replacements: list[ReplacementOut]
    counts: dict[str, int]
    timing_ms: dict[str, float]
    policy_applied: bool = False  # True when a signed-in institute policy decided the result
    reviewed: bool = False  # True when the request supplied reviewed spans (plan 004)
    model_version: str = MODEL_VERSION  # detection release that produced the result (plan 2.4)


def _reviewed_spans(text: str, spans: list[SpanIn]) -> list[Span]:
    """Validate user-reviewed spans like system predictions: known labels, inside the text.

    Overlaps are allowed (the redactor merges them, as it does for detector output)."""
    try:
        out = [
            Span(start=s.start, end=s.end, label=EntityType(s.label), source="review")
            for s in spans
        ]
        validate_spans_against_text(text, out)
    except (ValidationError, ValueError):  # never echo offsets or text back
        raise HTTPException(422, "reviewed spans are invalid") from None
    return out


# ------------------------------------------------------------------ app
@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    if os.environ.get("PRIVYMED_WARMUP", "1") == "1":
        # v2.0 (default) and RoBERTa; "hybrid_v1" shares RoBERTa's session, so it is cheap.
        for name in ("hybrid", "onnx"):
            if not available(name):
                continue
            try:
                get_detector(name).detect("Warm-up note for Pt Test Example, 01/01/2020.")
            except Exception as exc:  # stale/corrupt export: serve without this system
                _failed.add(name)
                _detectors.pop(name, None)
                log.error("system %s unavailable: %s at start-up", name, type(exc).__name__)
    yield


app = FastAPI(
    title="PrivyMed",
    version=RELEASE,
    lifespan=lifespan,
    docs_url=None,  # Swagger UI loads third-party scripts; the schema stays available
    redoc_url=None,
    openapi_url="/api/openapi.json",
)
app.add_middleware(PrivacyGuard)

# Routers are imported after the app (they need `app`-independent imports only).
from privymed.api import auth_routes, catalog_routes, library_routes  # noqa: E402

app.include_router(auth_routes.router)
app.include_router(catalog_routes.router)
app.include_router(library_routes.router)


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    # Never echo the submitted values back (the default handler includes "input").
    errors = [
        {"loc": list(e.get("loc", ())), "type": e.get("type"), "msg": e.get("msg")}
        for e in exc.errors()
    ]
    return JSONResponse({"detail": errors}, status_code=422)


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "version": RELEASE,
        "model_version": MODEL_VERSION,
        "systems": {n: {"available": available(n), "loaded": n in _detectors} for n in SYSTEMS},
    }


@app.get("/api/systems")
def systems() -> dict[str, Any]:
    return {
        "release": RELEASE,
        "model_version": MODEL_VERSION,
        "default": DEFAULT_SYSTEM,
        "systems": [
            {
                "name": n,
                "label": s["label"],
                "description": s["description"],
                "model_version": s["model_version"],
                "available": available(n),
            }
            for n, s in SYSTEMS.items()
        ],
        "modes": [m.value for m in Mode],
        "max_chars": MAX_CHARS,
        "disclaimer": DISCLAIMER,
    }


@app.get("/api/examples")
def examples() -> list[dict[str, str]]:
    return EXAMPLES


@app.post("/api/redact")
def redact(req: RedactRequest, request: Request) -> RedactResponse:
    if len(req.text) > MAX_CHARS:
        raise HTTPException(413, f"text longer than {MAX_CHARS} characters")
    try:
        req.text.encode("utf-8")
    except UnicodeEncodeError:  # lone surrogates: not valid text (review M10-C1 trigger)
        raise HTTPException(422, "text contains invalid characters") from None
    # Signed in (plan 001): the institute's policy decides system, mode and entity types,
    # whatever the request says, and every redaction is audited (counts only).
    sess = auth_routes.session_of(request)
    if sess is None and request.cookies.get(auth_routes.COOKIE):
        # Review P001-I1: an expired/revoked session must not silently become anonymous
        # (which would skip the institute policy and the audit).
        raise HTTPException(401, "session expired; sign in again")
    if sess is None and REQUIRE_LOGIN:  # review P001-I4: institute deployments
        raise HTTPException(401, "sign in required")
    allowed: set[str] | None = None
    if sess is not None:
        user, csrf = sess
        auth_routes.check_csrf(request, csrf)
        if user.must_change_password:  # plan 002
            raise HTTPException(403, auth_routes.PASSWORD_PENDING)
        if not user.can("process"):  # plan 002: e.g. viewers
            raise HTTPException(403, "your role does not allow processing documents")
        policy = auth_routes.store().get_policy(user.institute_id)
        req = req.model_copy(
            update={"system": policy.system, "mode": Mode(policy.mode), "indexed": policy.indexed}
        )
    req = req.model_copy(update={"system": resolve_system(req.system)})
    if sess is not None:
        allowed = policy_labels(policy.labels, req.system)
    reviewed = req.spans is not None
    given = _reviewed_spans(req.text, req.spans) if req.spans is not None else None
    if not reviewed:
        get_detector(req.system)  # load before taking a slot (and 503 on a broken system)
    if not _slots.acquire(timeout=QUEUE_TIMEOUT_S):  # review M10-I2: bounded CPU use
        raise HTTPException(503, "server busy, please retry")
    try:
        t0 = time.perf_counter()
        spans = given if given is not None else get_detector(req.system).detect(req.text)
        if allowed is not None:
            spans = [s for s in spans if s.label.value in allowed]
        t1 = time.perf_counter()
        result = Redactor(req.mode, indexed=req.indexed).redact(req.text, spans)
        t2 = time.perf_counter()
    finally:
        _slots.release()
    log.info(
        "redact system=%s mode=%s reviewed=%s %s",
        req.system, req.mode.value, reviewed, result.summary(),
    )  # fmt: skip
    if sess is not None:
        auth_routes.store().record(
            sess[0], req.system, req.mode.value, len(req.text), result.counts, reviewed=reviewed
        )
    return RedactResponse(
        system=req.system,
        mode=req.mode.value,
        indexed=req.indexed,
        spans=[
            SpanOut(start=s.start, end=s.end, label=s.label.value, score=round(s.score, 4))
            for s in spans
        ],
        redacted_text=result.text,
        replacements=[
            ReplacementOut(
                start=r.start,
                end=r.end,
                new_start=r.new_start,
                new_end=r.new_end,
                label=r.label.value,
                method=r.method,
            )
            for r in result.replacements
        ],
        counts=result.counts,
        timing_ms={"detect": round((t1 - t0) * 1000, 2), "redact": round((t2 - t1) * 1000, 2)},
        policy_applied=sess is not None,
        reviewed=reviewed,
        model_version=SYSTEMS[req.system]["model_version"],
    )


class ExtractResponse(BaseModel):
    text: str
    pages: int
    pages_without_text: int
    images: int


@app.post("/api/extract")
async def extract_file(
    request: Request,
    user: User = Depends(auth_routes.requires("process")),  # noqa: B008
) -> ExtractResponse:
    """Text of one Word or PDF file, for the user to check and then redact.

    Signed-in users only: reading an office file is more attack surface than reading text.
    The file is read in memory and never stored; its name is not sent."""
    kind = request.headers.get("x-file-kind", "")
    if kind not in ("docx", "pdf"):
        raise HTTPException(422, "only .docx and .pdf files are read here")
    data = await request.body()  # bounded by PrivacyGuard (UPLOAD_BODY_BYTES)

    def work() -> Any:
        if not _slots.acquire(timeout=QUEUE_TIMEOUT_S):
            raise HTTPException(503, "server busy, please retry")
        try:
            return extract(data, kind)
        finally:
            _slots.release()

    try:
        doc = await run_in_threadpool(work)
    except DocumentError as exc:  # fixed reasons, never file content
        raise HTTPException(422, str(exc)) from None
    if not doc.text.strip():
        raise HTTPException(422, "no text found: a scanned document cannot be read")
    if len(doc.text) > MAX_CHARS:
        raise HTTPException(
            413, f"the document has more than {MAX_CHARS} characters: use privymed-docs"
        )
    log.info(
        "extract kind=%s chars=%d pages=%d user_id=%d", kind, len(doc.text), doc.pages, user.id
    )
    return ExtractResponse(
        text=doc.text,
        pages=doc.pages,
        pages_without_text=doc.pages_without_text,
        images=doc.images,
    )


# The built React app (web/dist) is served at "/" when present; /api/* routes come first.
_DIST = find_repo_root() / "web" / "dist"
if _DIST.is_dir():
    app.mount("/", StaticFiles(directory=_DIST, html=True), name="web")


def startup_warnings(host: str, secure_cookies: str | None) -> list[str]:
    """Configuration problems worth a warning at start-up (no secrets, no request data)."""
    try:
        loopback = host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = False  # a host name other than localhost: assume it is reachable
    if loopback or secure_cookies == "1":
        return []
    return [
        f"listening on {host} with PRIVYMED_SECURE_COOKIES off: session cookies would be sent "
        "over plain HTTP; serve over HTTPS and set PRIVYMED_SECURE_COOKIES=1"
    ]


def main() -> None:
    import uvicorn

    from privymed.logging_utils import setup_logging

    setup_logging("INFO")
    host = os.environ.get("PRIVYMED_HOST", "127.0.0.1")
    for warning in startup_warnings(host, os.environ.get("PRIVYMED_SECURE_COOKIES")):
        log.warning(warning)
    forwarded = os.environ.get("PRIVYMED_FORWARDED_ALLOW_IPS", "127.0.0.1")
    if forwarded.strip() == "*":  # review P002-S3: anyone could spoof their address
        log.warning(
            "PRIVYMED_FORWARDED_ALLOW_IPS=* trusts X-Forwarded-For from every client, which "
            "lets them evade the sign-in and application rate limits; set the proxy's address"
        )
    uvicorn.run(
        app,
        host=host,
        port=int(os.environ.get("PRIVYMED_PORT", "8000")),
        access_log=False,  # PrivacyGuard logs method, path (no query), status, duration
        # Behind a reverse proxy, trust X-Forwarded-For only from it (sign-in rate limits use
        # the client address): set PRIVYMED_FORWARDED_ALLOW_IPS to the proxy's address.
        forwarded_allow_ips=forwarded,
    )


if __name__ == "__main__":
    main()

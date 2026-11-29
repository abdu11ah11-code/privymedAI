"""PrivyMed web API (Milestone 10).

Run: ``uv run privymed-serve`` (127.0.0.1:8000; ``PRIVYMED_HOST`` / ``PRIVYMED_PORT``).

Endpoints:
  GET  /api/health    liveness, which systems are available / loaded
  GET  /api/systems   detection systems and redaction modes the UI can offer
  GET  /api/examples  hand-written synthetic example notes
  POST /api/redact    detect + redact one text

Privacy design (CLAUDE.md rule 4, Milestone 10 gate "no input logging"):
* request text is never logged, stored or echoed in errors — validation errors return
  location, type and message only (FastAPI's default handler would return the input);
* unexpected errors log only the exception class (messages can contain span text);
* oversized requests are rejected from ``Content-Length`` before the body is read;
* API responses carry ``Cache-Control: no-store`` so browsers and proxies do not keep them.

Research prototype for synthetic text — not a certified de-identification tool.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from importlib.metadata import version
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from privymed.api.examples import EXAMPLES
from privymed.config import find_repo_root
from privymed.detectors.base import Detector
from privymed.logging_utils import get_logger
from privymed.redaction import Mode, Redactor

log = get_logger(__name__)

MAX_CHARS = 20_000  # per request; ~50 typical notes
MAX_BODY_BYTES = 4 * MAX_CHARS + 4_096  # UTF-8 worst case + JSON overhead
DISCLAIMER = (
    "Research prototype for SYNTHETIC clinical-style text. Do not enter real patient "
    "data. Not a certified de-identification tool; no regulatory compliance is claimed."
)
SystemName = Literal["hybrid", "onnx", "regex"]
DEFAULT_SYSTEM: SystemName = "hybrid"


# ------------------------------------------------------------------ detectors
def _threads() -> int | None:
    value = os.environ.get("PRIVYMED_THREADS")
    return int(value) if value else None


def _make_hybrid() -> Detector:
    from privymed.hybrid.fusion import HybridDetector

    return HybridDetector(backend="onnx", threads=_threads(), batch_size=1)


def _make_onnx() -> Detector:
    from privymed.onnx.runtime import OnnxDetector

    return OnnxDetector(variant="fp32", threads=_threads(), batch_size=1)


def _make_regex() -> Detector:
    from privymed.detectors.regex import RegexDetector

    return RegexDetector()


def _model_ready() -> bool:
    from privymed.onnx.runtime import default_model_dir

    return (find_repo_root() / default_model_dir() / "model.fp32.onnx").is_file()


SYSTEMS: dict[str, dict[str, Any]] = {
    "hybrid": {
        "label": "Hybrid (RoBERTa + rules)",
        "description": "Fine-tuned RoBERTa (ONNX) refined by three dev-validated rules. "
        "Best dev result: strict F1 0.994, 8 of 105,050 PII characters missed.",
        "factory": _make_hybrid,
        "needs_model": True,
    },
    "onnx": {
        "label": "RoBERTa only",
        "description": "Fine-tuned RoBERTa token classifier (ONNX fp32), no rules.",
        "factory": _make_onnx,
        "needs_model": True,
    },
    "regex": {
        "label": "Regex rules",
        "description": "Hand-written patterns and cues: fast, weaker on names.",
        "factory": _make_regex,
        "needs_model": False,
    },
}
_detectors: dict[str, Detector] = {}
_lock = threading.Lock()


def available(name: str) -> bool:
    return not SYSTEMS[name]["needs_model"] or _model_ready()


def get_detector(name: str) -> Detector:
    if name not in _detectors:
        with _lock:
            if name not in _detectors:
                if not available(name):
                    raise HTTPException(503, f"system {name!r} is not available (no model)")
                _detectors[name] = SYSTEMS[name]["factory"]()
    return _detectors[name]


# ------------------------------------------------------------------ schemas
class RedactRequest(BaseModel):
    text: str
    system: SystemName = DEFAULT_SYSTEM
    mode: Mode = Mode.LABEL
    indexed: bool = False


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
    spans: list[SpanOut]
    redacted_text: str
    replacements: list[ReplacementOut]
    counts: dict[str, int]
    timing_ms: dict[str, float]


# ------------------------------------------------------------------ app
@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    if os.environ.get("PRIVYMED_WARMUP", "1") == "1" and available(DEFAULT_SYSTEM):
        get_detector(DEFAULT_SYSTEM).detect("Warm-up note for Pt Test Example, 01/01/2020.")
    yield


app = FastAPI(
    title="PrivyMed",
    version=version("privymed"),
    lifespan=lifespan,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
)


@app.middleware("http")
async def guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    length = request.headers.get("content-length")
    if length is not None and (not length.isdigit() or int(length) > MAX_BODY_BYTES):
        return JSONResponse({"detail": "request body too large"}, status_code=413)
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "frame-ancestors 'self' https://huggingface.co https://*.hf.space"
    )
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    # Never echo the submitted values back (the default handler includes "input").
    errors = [
        {"loc": list(e.get("loc", ())), "type": e.get("type"), "msg": e.get("msg")}
        for e in exc.errors()
    ]
    return JSONResponse({"detail": errors}, status_code=422)


@app.exception_handler(Exception)
async def unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
    log.error("unhandled %s while serving a request", type(exc).__name__)  # no message/text
    return JSONResponse({"detail": "internal error"}, status_code=500)


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "version": version("privymed"),
        "systems": {n: {"available": available(n), "loaded": n in _detectors} for n in SYSTEMS},
    }


@app.get("/api/systems")
def systems() -> dict[str, Any]:
    return {
        "default": DEFAULT_SYSTEM,
        "systems": [
            {
                "name": n,
                "label": s["label"],
                "description": s["description"],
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
def redact(req: RedactRequest) -> RedactResponse:
    if len(req.text) > MAX_CHARS:
        raise HTTPException(413, f"text longer than {MAX_CHARS} characters")
    detector = get_detector(req.system)
    t0 = time.perf_counter()
    spans = detector.detect(req.text)
    t1 = time.perf_counter()
    result = Redactor(req.mode, indexed=req.indexed).redact(req.text, spans)
    t2 = time.perf_counter()
    log.info("redact system=%s mode=%s %s", req.system, req.mode.value, result.summary())
    return RedactResponse(
        system=req.system,
        mode=req.mode.value,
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
    )


# The built React app (web/dist) is served at "/" when present.
_DIST = find_repo_root() / "web" / "dist"
if _DIST.is_dir():
    app.mount("/", StaticFiles(directory=_DIST, html=True), name="web")


def main() -> None:
    import uvicorn

    from privymed.logging_utils import setup_logging

    setup_logging("INFO")
    uvicorn.run(
        app,
        host=os.environ.get("PRIVYMED_HOST", "127.0.0.1"),
        port=int(os.environ.get("PRIVYMED_PORT", "8000")),
        access_log=True,  # method, path and status only — bodies are never logged
    )


if __name__ == "__main__":
    main()

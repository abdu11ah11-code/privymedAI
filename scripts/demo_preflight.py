"""Demo-day preflight: check, start the server, prove it works, print READY (PKLI Phase 0).

Run 30 minutes before a demo, from the repository root:

    uv run --no-sync python scripts/demo_preflight.py           # keeps the server running
    uv run --no-sync python scripts/demo_preflight.py --check-only   # check, then stop it

Use ``--no-sync`` (or ``.venv\\Scripts\\python``): a plain ``uv run`` re-checks the lock file
and contacts github.com for the spaCy wheel; without internet it fails after ~46 s (measured,
docs/pilot/DEMO_DAY_CHECKLIST.md). The server itself needs no network.

Steps, each failing with a plain message:

1. the project's Python environment has the web app's packages;
2. the port is free (another server, e.g. a forgotten earlier run, often holds 8000);
3. the hybrid's ONNX model, tokenizer and export record are present, and the model file's
   SHA-256 matches the export record (a truncated copy or partial download is refused);
4. the built web page (``web/dist``) is present (the API works without it, the UI does not);
5. start ``privymed.api.app`` with network access blocked (dead proxy, Hugging Face offline),
   wait until ``/api/health`` reports the hybrid loaded;
6. redact one hand-written synthetic note and check the fake name is gone.

Prints counts and timings only, never note text (CLAUDE.md rule 4).
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_MODULES = ("fastapi", "uvicorn", "onnxruntime", "tokenizers", "yaml")
MODEL_FILES = ("model.fp32.onnx", "tokenizer.json", "privymed_onnx_record.json")
# Synthetic: invented name and number, not a real person.
SAMPLE_NAME = "Zarmina Qadeer"
SAMPLE_NOTE = f"Pt {SAMPLE_NAME}, MRN 88-41207, seen on 03/02/2025. Call 0300-5550123."
DEAD_PROXY = "http://127.0.0.1:9"  # nothing listens there: a network call fails at once


class PreflightError(Exception):
    """A check failed; the message says what to do."""


def check_environment() -> None:
    missing = [m for m in REQUIRED_MODULES if importlib.util.find_spec(m) is None]
    if missing:
        raise PreflightError(
            f"missing packages {missing}: run this with the project environment "
            "(uv run --no-sync python scripts/demo_preflight.py); if the environment is new, "
            "run 'uv sync' once while online"
        )


def port_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1)
        return s.connect_ex((host, port)) != 0


def hybrid_model_dir(root: Path = ROOT) -> Path:
    """The model behind the server's default "hybrid" (v2.0). Without it the server would
    quietly serve the older 9-type model instead."""
    import yaml

    data = yaml.safe_load((root / "configs/selected_models.yaml").read_text(encoding="utf-8"))
    return root / "models/onnx" / Path(data["hybrid_v2"]["checkpoint"]).name


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def check_model(model_dir: Path) -> None:
    missing = [f for f in MODEL_FILES if not (model_dir / f).is_file()]
    if missing:
        raise PreflightError(
            f"model files missing in {model_dir}: {missing}. Copy models/onnx from the "
            "laptop's backup (or run privymed-onnx-export) before the demo"
        )
    record = json.loads((model_dir / "privymed_onnx_record.json").read_text(encoding="utf-8"))
    expected = record.get("files", {}).get("model.fp32.onnx", {}).get("sha256")
    if not expected:
        raise PreflightError("export record lists no SHA-256 for model.fp32.onnx")
    if sha256_file(model_dir / "model.fp32.onnx") != expected:
        raise PreflightError(
            "model.fp32.onnx does not match its export record (truncated or wrong copy)"
        )


def get_json(url: str, timeout: float = 2.0) -> dict[str, Any]:
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))  # type: ignore[no-any-return]


def post_json(url: str, body: dict[str, Any], timeout: float = 30.0) -> dict[str, Any]:
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))  # type: ignore[no-any-return]


def hybrid_ready(health: dict[str, Any]) -> bool:
    hybrid = health.get("systems", {}).get("hybrid", {})
    return bool(hybrid.get("available") and hybrid.get("loaded"))


def offline_env(port: int) -> dict[str, str]:
    """The server's environment: any accidental network call fails fast instead of hanging."""
    return {
        **os.environ,
        "PRIVYMED_PORT": str(port),
        "PRIVYMED_WARMUP": "1",
        "PYTHONIOENCODING": "utf-8",
        "HF_HUB_OFFLINE": "1",
        "HTTP_PROXY": DEAD_PROXY,
        "HTTPS_PROXY": DEAD_PROXY,
        "NO_PROXY": "127.0.0.1,localhost",
    }


def wait_ready(proc: subprocess.Popen[bytes], base: str, timeout_s: float) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise PreflightError(
                f"the server exited with code {proc.returncode} during start-up; its log is above"
            )
        try:
            health = get_json(f"{base}/api/health")
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            time.sleep(0.25)  # lifespan warm-up still running: not listening yet
            continue
        if not hybrid_ready(health):
            raise PreflightError(
                "server is up but the hybrid did not load (see 'system hybrid unavailable' "
                "in the log above); check the model files"
            )
        return health
    raise PreflightError(f"server not ready after {timeout_s:.0f} s")


def check_redaction(base: str) -> dict[str, Any]:
    body = {"text": SAMPLE_NOTE, "system": "hybrid", "mode": "label"}
    out = post_json(f"{base}/api/redact", body)
    if not out.get("spans") or SAMPLE_NAME.split()[0] in out.get("redacted_text", ""):
        raise PreflightError("the test redaction did not remove the synthetic name")
    return out


def run(args: argparse.Namespace) -> int:
    t0 = time.perf_counter()
    base = f"http://127.0.0.1:{args.port}"
    check_environment()
    if not port_free("127.0.0.1", args.port):
        raise PreflightError(
            f"port {args.port} is already in use (an earlier server or another app). Close "
            f"it, or run with --port {args.port + 10} and open that address instead"
        )
    model_dir = hybrid_model_dir()
    check_model(model_dir)
    print(f"[ok] environment, port {args.port} free, model files + SHA-256 "
          f"({time.perf_counter() - t0:.1f} s)", flush=True)  # fmt: skip
    if not (ROOT / "web/dist/index.html").is_file():
        print("[warn] web/dist missing: the API will run but the page will not. Build it "
              "while online: cd web; npm ci; npm run build", flush=True)  # fmt: skip
    t1 = time.perf_counter()
    proc = subprocess.Popen(
        [sys.executable, "-m", "privymed.api.app"], cwd=ROOT, env=offline_env(args.port)
    )
    try:
        health = wait_ready(proc, base, args.timeout)
        t2 = time.perf_counter()
        out = check_redaction(base)
        t3 = time.perf_counter()
    except BaseException:
        proc.terminate()
        proc.wait(timeout=10)
        raise
    print(f"[ok] server ready with network blocked: release {health['version']}, model "
          f"{health['model_version']}, start-up {t2 - t1:.1f} s", flush=True)  # fmt: skip
    print(f"[ok] test redaction: {len(out['spans'])} spans, {(t3 - t2) * 1000:.0f} ms", flush=True)
    print(f"\nREADY  {base}/   (total {t3 - t0:.1f} s)\n", flush=True)
    if args.check_only:
        proc.terminate()
        proc.wait(timeout=10)
        return 0
    print("Server running. Press Ctrl+C to stop it.", flush=True)
    try:
        return proc.wait()
    except KeyboardInterrupt:
        proc.terminate()
        proc.wait(timeout=10)
        return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=int(os.environ.get("PRIVYMED_PORT", "8000")))
    parser.add_argument("--timeout", type=float, default=120.0, help="seconds to wait")
    parser.add_argument("--check-only", action="store_true", help="stop the server after")
    try:
        sys.exit(run(parser.parse_args()))
    except PreflightError as exc:
        print(f"\nNOT READY: {exc}", file=sys.stderr, flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()

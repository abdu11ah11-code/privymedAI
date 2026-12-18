"""Download the ONNX models for the web app if they are not already present (Milestone 11;
model v2.0, release 1.3.0).

Used by the Docker image at start-up. Standard library only (urllib, hashlib).

Two models, each optional and independent:
* **model v1.2** (RoBERTa, the ``hybrid_v1`` / ``onnx`` systems) into
  ``PRIVYMED_MODEL_DIR`` (default ``models/onnx/roberta_s7``), from ``PRIVYMED_MODEL_URL`` or
  ``PRIVYMED_MODEL_REPO``;
* **model v2.0** (OpenMed PII Small, the default ``hybrid``) into ``PRIVYMED_MODEL_V2_DIR``
  (default ``models/onnx/openmed_small_v2_s42``), from ``PRIVYMED_MODEL_V2_URL`` or
  ``PRIVYMED_MODEL_V2_REPO``. With no v2 source the server serves "hybrid" with model v1.2.

Sources: a base URL whose files are fetched as ``<url>/<name>``, or a public Hugging Face model
repo id, fetched from ``https://huggingface.co/<repo>/resolve/main/<name>``.

Offline: a model already present is checked against the SHA-256 in its own export record and
used without any network access; a mismatch is refused. A downloaded model must match the
record it came with, so a corrupted or substituted download is refused. Logs file names and
sizes only.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = Path(os.environ.get("PRIVYMED_MODEL_DIR", ROOT / "models" / "onnx" / "roberta_s7"))
TARGET_V2 = Path(
    os.environ.get("PRIVYMED_MODEL_V2_DIR", ROOT / "models" / "onnx" / "openmed_small_v2_s42")
)
SMALL_FILES = (
    "privymed_onnx_record.json",
    "privymed_train_record.json",
    "config.json",
    "tokenizer.json",
    "tokenizer_config.json",
)
MODEL_FILE = "model.fp32.onnx"


def _base_url(prefix: str = "PRIVYMED_MODEL") -> str | None:
    url = os.environ.get(f"{prefix}_URL")
    if url:
        return url.rstrip("/")
    repo = os.environ.get(f"{prefix}_REPO")
    if repo:
        return f"https://huggingface.co/{repo}/resolve/main"
    return None


def _download(url: str, dest: Path) -> None:
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(url, timeout=600) as resp, tmp.open("wb") as fh:
        while chunk := resp.read(1 << 20):
            fh.write(chunk)
    tmp.replace(dest)
    print(f"fetched {dest.name} ({dest.stat().st_size / 1e6:.1f} MB)", flush=True)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def _expected_sha(target: Path) -> str:
    record = json.loads((target / SMALL_FILES[0]).read_text(encoding="utf-8"))
    return str(record["files"][MODEL_FILE]["sha256"])


def fetch(target: Path, base: str | None, label: str) -> bool:
    """Make ``target`` hold a verified model; returns False if it is absent and has no source."""
    present = (target / MODEL_FILE).is_file() and all((target / f).is_file() for f in SMALL_FILES)
    if present:
        if _sha256(target / MODEL_FILE) != _expected_sha(target):
            sys.exit(
                f"{label}: {MODEL_FILE} does not match its export record; refusing to serve it"
            )
        print(f"{label}: model already present and verified", flush=True)
        return True
    if base is None:
        return False
    target.mkdir(parents=True, exist_ok=True)
    for name in SMALL_FILES:
        _download(f"{base}/{name}", target / name)
    _download(f"{base}/{MODEL_FILE}", target / MODEL_FILE)
    if _sha256(target / MODEL_FILE) != _expected_sha(target):
        (target / MODEL_FILE).unlink()
        sys.exit(f"{label}: {MODEL_FILE}: SHA-256 does not match the export record; refusing")
    print(f"{label}: model verified against the export record", flush=True)
    return True


def main() -> None:
    if not fetch(TARGET, _base_url("PRIVYMED_MODEL"), "model v1.2"):
        sys.exit("set PRIVYMED_MODEL_REPO (or PRIVYMED_MODEL_URL) to download model v1.2")
    if not fetch(TARGET_V2, _base_url("PRIVYMED_MODEL_V2"), "model v2.0"):
        print("model v2.0: no source set (PRIVYMED_MODEL_V2_REPO / _URL) and not present; "
              "the default hybrid will run model v1.2", flush=True)  # fmt: skip


if __name__ == "__main__":
    main()

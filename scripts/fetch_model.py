"""Download the ONNX model for the web app if it is not already present (Milestone 11).

Used by the Docker image at start-up. Standard library only (urllib, hashlib).

Source, in order of preference:
* ``PRIVYMED_MODEL_URL`` — a base URL whose files are fetched as ``<url>/<name>``;
* ``PRIVYMED_MODEL_REPO`` — a public Hugging Face model repo id ("user/privymed-roberta-onnx"),
  fetched from ``https://huggingface.co/<repo>/resolve/main/<name>``.

The export record is fetched first; the model file must match the SHA-256 it lists, so a
corrupted or substituted download is refused. Logs file names and sizes only.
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
SMALL_FILES = (
    "privymed_onnx_record.json",
    "privymed_train_record.json",
    "config.json",
    "tokenizer.json",
    "tokenizer_config.json",
)
MODEL_FILE = "model.fp32.onnx"


def _base_url() -> str:
    url = os.environ.get("PRIVYMED_MODEL_URL")
    if url:
        return url.rstrip("/")
    repo = os.environ.get("PRIVYMED_MODEL_REPO")
    if repo:
        return f"https://huggingface.co/{repo}/resolve/main"
    raise SystemExit("set PRIVYMED_MODEL_REPO (or PRIVYMED_MODEL_URL) to download the model")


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


def main() -> None:
    if (TARGET / MODEL_FILE).is_file() and all((TARGET / f).is_file() for f in SMALL_FILES):
        print("model already present", flush=True)
        return
    base = _base_url()
    TARGET.mkdir(parents=True, exist_ok=True)
    for name in SMALL_FILES:
        _download(f"{base}/{name}", TARGET / name)
    expected = json.loads((TARGET / SMALL_FILES[0]).read_text(encoding="utf-8"))["files"][
        MODEL_FILE
    ]
    _download(f"{base}/{MODEL_FILE}", TARGET / MODEL_FILE)
    if _sha256(TARGET / MODEL_FILE) != expected["sha256"]:
        (TARGET / MODEL_FILE).unlink()
        sys.exit(f"{MODEL_FILE}: SHA-256 does not match the export record; refusing to serve it")
    print("model verified against the export record", flush=True)


if __name__ == "__main__":
    main()

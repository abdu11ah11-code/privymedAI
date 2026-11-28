"""Hybrid with the real checkpoint: single-document and batched paths must agree (slow)."""

from __future__ import annotations

from pathlib import Path

import pytest

from privymed.config import find_repo_root

ROOT = find_repo_root()
DEV = ROOT / "data/synthetic/v1/dev.jsonl"
pytestmark = pytest.mark.slow


@pytest.mark.skipif(
    not DEV.is_file() or not (ROOT / "models/roberta_s7").is_dir(), reason="needs data + checkpoint"
)
def test_detect_and_detect_batch_agree_on_dev_sample() -> None:
    from privymed.hybrid.fusion import HybridDetector
    from privymed.io import read_documents

    docs = read_documents(Path(DEV))[:60]
    det = HybridDetector()
    batched = det.detect_batch([d.text for d in docs])
    single = [det.detect(d.text) for d in docs]
    assert [[x.key for x in b] for b in batched] == [[x.key for x in s] for s in single]
    assert det.config()["model"]["weights_sha256"]  # report identifies the exact weights

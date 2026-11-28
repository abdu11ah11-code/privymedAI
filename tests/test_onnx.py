"""ONNX Runtime detector (Milestone 9). Model-dependent tests skip if no export exists."""

from __future__ import annotations

import numpy as np
import pytest

from privymed.config import find_repo_root
from privymed.onnx.runtime import DEFAULT_DIR, OnnxDetector, OnnxTokenClassifier

MODEL_DIR = find_repo_root() / DEFAULT_DIR
needs_model = pytest.mark.skipif(
    not (MODEL_DIR / "model.fp32.onnx").is_file(), reason="run privymed-onnx-export first"
)
TEXTS = [
    "Pt Ayesha Khan (DOB 05/03/1984) seen by Dr. Imran Malik at City Care Hospital.",
    "Call 0300-1234567 or email ayesha.khan@gmail.com. CNIC 35202-1234567-8.",
    "No identifiers in this sentence at all.",
]


def test_unknown_variant_and_params_rejected() -> None:
    from privymed.evaluation.runner import SYSTEMS

    with pytest.raises(ValueError):
        OnnxDetector(variant="fp16")
    with pytest.raises(ValueError):
        SYSTEMS["onnx"](variant="int8", batch=4)


def test_numpy_softmax_scores_match_definition() -> None:
    class FakeSession:
        def run(self, _names, feeds):  # type: ignore[no-untyped-def]
            b, t = feeds["input_ids"].shape
            logits = np.zeros((b, t, 3), dtype=np.float32)
            logits[..., 2] = 1000.0  # huge logits must not overflow (stable softmax)
            return [logits]

    runner = OnnxTokenClassifier(FakeSession(), tokenizer=None)
    conf, ids = runner._scores(np.zeros((2, 4), np.int64), np.ones((2, 4), np.int64))
    assert ids.shape == (2, 4) and (ids == 2).all()
    assert np.allclose(conf, 1.0)


@needs_model
def test_onnx_fp32_matches_pytorch_span_for_span() -> None:
    from privymed.detectors.transformer import TransformerDetector

    torch_spans = TransformerDetector(device="cpu").detect_batch(TEXTS)
    onnx_spans = OnnxDetector(variant="fp32").detect_batch(TEXTS)
    for a, b in zip(torch_spans, onnx_spans, strict=True):
        assert [s.key for s in a] == [s.key for s in b]
        assert all(abs(x.score - y.score) < 1e-4 for x, y in zip(a, b, strict=True))


@needs_model
def test_onnx_single_and_batch_agree() -> None:
    det = OnnxDetector(variant="int8", threads=2)
    batch = det.detect_batch(TEXTS)
    single = [det.detect(t) for t in TEXTS]
    assert [[s.key for s in d] for d in batch] == [[s.key for s in d] for d in single]
    assert det.config()["file_sha256"]

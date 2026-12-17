"""OnnxDetector device choice (PKLI Phase 1): CPU by default, CUDA only when available,
otherwise a warning and the CPU. Fake ``onnxruntime`` modules: no model, no GPU needed."""

from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest

from privymed.onnx.runtime import OnnxDetector


def fake_ort(providers: list[str]) -> SimpleNamespace:
    calls: list[str] = []
    return SimpleNamespace(
        get_available_providers=lambda: providers,
        preload_dlls=lambda: calls.append("preload"),
        calls=calls,
    )


def test_cpu_is_the_default() -> None:
    det = OnnxDetector(device="cpu")
    assert det.device == "cpu" and OnnxDetector().device == "cpu"
    assert det._providers(fake_ort(["CUDAExecutionProvider", "CPUExecutionProvider"])) == [
        "CPUExecutionProvider"
    ]


def test_cuda_is_used_when_available() -> None:
    ort = fake_ort(["CUDAExecutionProvider", "CPUExecutionProvider"])
    assert OnnxDetector(device="cuda")._providers(ort) == [
        "CUDAExecutionProvider",
        "CPUExecutionProvider",
    ]
    assert ort.calls == ["preload"]


def test_cuda_falls_back_to_cpu_with_a_warning(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        providers = OnnxDetector(device="cuda")._providers(fake_ort(["CPUExecutionProvider"]))
    assert providers == ["CPUExecutionProvider"]
    assert "running on the CPU" in caplog.text


def test_unknown_device_is_refused() -> None:
    with pytest.raises(ValueError, match="device"):
        OnnxDetector(device="tpu")

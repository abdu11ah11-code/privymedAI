"""scripts/demo_preflight.py (PKLI Phase 0): the checks that run before the server starts.
No server, no network, no model: temporary files only."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import socket
from pathlib import Path
from types import ModuleType

import pytest

from privymed.config import find_repo_root


@pytest.fixture(scope="module")
def pf() -> ModuleType:
    path = find_repo_root() / "scripts" / "demo_preflight.py"
    spec = importlib.util.spec_from_file_location("demo_preflight_under_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _model_dir(tmp_path: Path, model: bytes, recorded: bytes) -> Path:
    (tmp_path / "model.fp32.onnx").write_bytes(model)
    (tmp_path / "tokenizer.json").write_text("{}")
    record = {"files": {"model.fp32.onnx": {"sha256": hashlib.sha256(recorded).hexdigest()}}}
    (tmp_path / "privymed_onnx_record.json").write_text(json.dumps(record))
    return tmp_path


def test_model_matching_its_record_passes(pf: ModuleType, tmp_path: Path) -> None:
    pf.check_model(_model_dir(tmp_path, b"weights", b"weights"))


def test_truncated_model_is_refused(pf: ModuleType, tmp_path: Path) -> None:
    with pytest.raises(pf.PreflightError, match="does not match"):
        pf.check_model(_model_dir(tmp_path, b"weig", b"weights"))


def test_missing_tokenizer_is_named(pf: ModuleType, tmp_path: Path) -> None:
    d = _model_dir(tmp_path, b"w", b"w")
    (d / "tokenizer.json").unlink()
    with pytest.raises(pf.PreflightError, match=r"tokenizer\.json"):
        pf.check_model(d)


def test_busy_port_is_detected(pf: ModuleType) -> None:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        port = s.getsockname()[1]
        assert not pf.port_free("127.0.0.1", port)
    assert pf.port_free("127.0.0.1", port)


def test_hybrid_ready_needs_available_and_loaded(pf: ModuleType) -> None:
    assert pf.hybrid_ready({"systems": {"hybrid": {"available": True, "loaded": True}}})
    assert not pf.hybrid_ready({"systems": {"hybrid": {"available": True, "loaded": False}}})
    assert not pf.hybrid_ready({"systems": {}})


def test_server_env_blocks_network_but_not_localhost(pf: ModuleType) -> None:
    env = pf.offline_env(8123)
    assert env["PRIVYMED_PORT"] == "8123"
    assert env["HTTPS_PROXY"] == env["HTTP_PROXY"] == pf.DEAD_PROXY
    assert env["HF_HUB_OFFLINE"] == "1"
    assert "127.0.0.1" in env["NO_PROXY"]


def test_hybrid_model_dir_follows_the_registry(pf: ModuleType) -> None:
    assert pf.hybrid_model_dir().parent == find_repo_root() / "models" / "onnx"


def test_preflight_checks_the_model_the_server_loads(pf: ModuleType) -> None:
    from privymed.api.app import DEFAULT_SYSTEM, SYSTEMS, _onnx_dir

    assert pf.hybrid_model_dir().name == _onnx_dir(SYSTEMS[DEFAULT_SYSTEM]["model"]).name

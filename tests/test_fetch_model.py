"""scripts/fetch_model.py (Milestone 11): download, verify against the export record, refuse
mismatches. Uses file:// URLs — no network."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

from privymed.config import find_repo_root


def _load(monkeypatch: pytest.MonkeyPatch, target: Path, url: str) -> ModuleType:
    monkeypatch.setenv("PRIVYMED_MODEL_DIR", str(target))
    monkeypatch.setenv("PRIVYMED_MODEL_V2_DIR", str(target.parent / (target.name + "_v2")))
    monkeypatch.delenv("PRIVYMED_MODEL_V2_URL", raising=False)
    monkeypatch.delenv("PRIVYMED_MODEL_V2_REPO", raising=False)
    monkeypatch.setenv("PRIVYMED_MODEL_URL", url)
    path = find_repo_root() / "scripts" / "fetch_model.py"
    spec = importlib.util.spec_from_file_location("fetch_model_under_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _source(tmp_path: Path, model_bytes: bytes, recorded: bytes) -> str:
    src = tmp_path / "src"
    src.mkdir()
    (src / "model.fp32.onnx").write_bytes(model_bytes)
    record = {"files": {"model.fp32.onnx": {"sha256": hashlib.sha256(recorded).hexdigest()}}}
    (src / "privymed_onnx_record.json").write_text(json.dumps(record))
    for name in (
        "privymed_train_record.json",
        "config.json",
        "tokenizer.json",
        "tokenizer_config.json",
    ):
        (src / name).write_text("{}")
    return src.as_uri()


def test_downloads_and_verifies(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    url = _source(tmp_path, b"fake model", b"fake model")
    target = tmp_path / "out"
    _load(monkeypatch, target, url).main()
    assert (target / "model.fp32.onnx").read_bytes() == b"fake model"
    assert not list(target.glob("*.part"))


def test_refuses_a_model_that_does_not_match_the_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = _source(tmp_path, b"tampered", b"original")
    target = tmp_path / "out"
    with pytest.raises(SystemExit):
        _load(monkeypatch, target, url).main()
    assert not (target / "model.fp32.onnx").exists()


def test_no_source_configured(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module = _load(monkeypatch, tmp_path / "empty", "")
    monkeypatch.delenv("PRIVYMED_MODEL_URL")
    monkeypatch.delenv("PRIVYMED_MODEL_REPO", raising=False)
    with pytest.raises(SystemExit):
        module.main()


def test_skips_when_present(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    url = _source(tmp_path, b"m", b"m")
    target = tmp_path / "out"
    module = _load(monkeypatch, target, url)
    module.main()
    module.main()
    assert "already present and verified" in capsys.readouterr().out
    assert sys.modules.get("fetch_model_under_test") is None


def test_v2_model_is_fetched_and_verified_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    v1 = _source(tmp_path / "a", b"v1 model", b"v1 model")
    v2 = _source(tmp_path / "b", b"v2 model", b"v2 model")
    target = tmp_path / "out"
    module = _load(monkeypatch, target, v1)
    monkeypatch.setenv("PRIVYMED_MODEL_V2_URL", v2)
    module.main()
    assert (target.parent / "out_v2" / "model.fp32.onnx").read_bytes() == b"v2 model"


def test_a_present_model_that_was_changed_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = _source(tmp_path, b"model", b"model")
    target = tmp_path / "out"
    module = _load(monkeypatch, target, url)
    module.main()
    (target / "model.fp32.onnx").write_bytes(b"modified on disk")
    with pytest.raises(SystemExit, match="does not match"):
        module.main()


def test_no_v2_source_is_not_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    url = _source(tmp_path, b"m", b"m")
    _load(monkeypatch, tmp_path / "out", url).main()
    assert "will run model v1.2" in capsys.readouterr().out

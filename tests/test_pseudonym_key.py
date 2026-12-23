"""Where the pseudonym key comes from, and how short keys are refused."""

from __future__ import annotations

from pathlib import Path

import pytest

from privymed.redaction.pseudonym import KEY_ENV, MIN_KEY_BYTES, load_key

SYNTHETIC_KEY = b"synthetic-test-key-0123456789"


def test_key_file_is_read_and_stripped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(KEY_ENV, "a-different-synthetic-key-xyz")
    path = tmp_path / "pseudonym.key"
    path.write_bytes(SYNTHETIC_KEY + b"\r\n")
    assert load_key(str(path)) == SYNTHETIC_KEY  # the file wins over the variable


def test_environment_key_is_stripped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(KEY_ENV, "  " + SYNTHETIC_KEY.decode() + "\n")
    assert load_key() == SYNTHETIC_KEY


@pytest.mark.parametrize("length", [0, 1, MIN_KEY_BYTES - 1])
def test_short_key_files_are_refused(tmp_path: Path, length: int) -> None:
    path = tmp_path / "short.key"
    path.write_bytes(b"k" * length)
    with pytest.raises(SystemExit, match=str(MIN_KEY_BYTES)):
        load_key(str(path))


def test_a_key_of_exactly_the_minimum_length_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(KEY_ENV, "k" * MIN_KEY_BYTES)
    assert len(load_key()) == MIN_KEY_BYTES

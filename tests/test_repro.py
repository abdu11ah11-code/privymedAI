"""Reproducibility helpers."""

from __future__ import annotations

import logging
import random

import numpy as np
import pytest

from privymed.repro import check_hash_seed, set_global_seed


def test_set_global_seed_makes_random_and_numpy_repeat() -> None:
    set_global_seed(123)
    first = (random.random(), float(np.random.rand()))
    set_global_seed(123)
    assert (random.random(), float(np.random.rand())) == first


@pytest.mark.parametrize("value", [None, "random"])
def test_check_hash_seed_warns_when_not_fixed(
    value: str | None, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    if value is None:
        monkeypatch.delenv("PYTHONHASHSEED", raising=False)
    else:
        monkeypatch.setenv("PYTHONHASHSEED", value)
    with caplog.at_level(logging.WARNING, logger="privymed.repro"):
        assert check_hash_seed() is False
    assert "PYTHONHASHSEED" in caplog.text


def test_check_hash_seed_accepts_fixed_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYTHONHASHSEED", "0")
    assert check_hash_seed() is True

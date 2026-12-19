"""Logging setup helpers."""

from __future__ import annotations

import logging
from collections.abc import Iterator

import pytest

from privymed.logging_utils import _FORMAT, get_logger, setup_logging


@pytest.fixture
def restore_root_logger() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    yield
    root.handlers[:] = handlers
    root.setLevel(level)


@pytest.mark.usefixtures("restore_root_logger")
def test_setup_logging_sets_level_and_format() -> None:
    setup_logging("WARNING")
    root = logging.getLogger()
    assert root.level == logging.WARNING
    assert root.handlers
    formatter = root.handlers[0].formatter
    assert formatter is not None
    assert formatter._fmt == _FORMAT


@pytest.mark.usefixtures("restore_root_logger")
def test_setup_logging_replaces_earlier_handlers() -> None:
    setup_logging("INFO")
    setup_logging("DEBUG")
    root = logging.getLogger()
    assert len(root.handlers) == 1
    assert root.level == logging.DEBUG


def test_get_logger_returns_named_logger() -> None:
    assert get_logger("privymed.example") is logging.getLogger("privymed.example")

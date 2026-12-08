"""The Docker image is the hospital install: its environment must carry the institute settings."""

from __future__ import annotations

import pytest

from privymed.config import find_repo_root

DOCKERFILE = (find_repo_root() / "Dockerfile").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "setting",
    [
        "PRIVYMED_REQUIRE_LOGIN=1",  # no anonymous redaction (THREAT_MODEL, review P001-I4)
        "PRIVYMED_SECURE_COOKIES=1",  # session cookie only over HTTPS
        "PRIVYMED_UPLOADS=0",  # owner decision, launch plan 1.5
    ],
)
def test_hospital_settings_are_set(setting: str) -> None:
    assert setting in DOCKERFILE

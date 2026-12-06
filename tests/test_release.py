"""Launch plan 2.4: one release and one model version, the same everywhere they appear."""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from privymed import __version__
from privymed.api import app as api
from privymed.config import find_repo_root
from privymed.release import MODEL_VERSION, RELEASE

ROOT = find_repo_root()


def test_every_copy_of_the_versions_agrees() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    package = json.loads((ROOT / "web/package.json").read_text(encoding="utf-8"))
    web = (ROOT / "web/src/version.ts").read_text(encoding="utf-8")
    assert RELEASE == __version__ == pyproject["project"]["version"] == package["version"]
    assert f'RELEASE = "{RELEASE}"' in web
    assert f'MODEL_VERSION = "{MODEL_VERSION}"' in web
    assert re.fullmatch(r"\d+\.\d+\.\d+", RELEASE)
    assert re.fullmatch(r"\d+\.\d+", MODEL_VERSION)


def test_release_notes_cover_the_current_versions() -> None:
    notes = (ROOT / "docs/RELEASES.md").read_text(encoding="utf-8")
    assert f"## {RELEASE}, detection model v{MODEL_VERSION} " in notes
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"## [{RELEASE}]" in changelog


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("PRIVYMED_WARMUP", "0")
        with TestClient(api.app, raise_server_exceptions=False) as c:
            yield c


def test_api_reports_the_versions(client: TestClient) -> None:
    health = client.get("/api/health").json()
    assert (health["version"], health["model_version"]) == (RELEASE, MODEL_VERSION)
    systems = client.get("/api/systems").json()
    assert (systems["release"], systems["model_version"]) == (RELEASE, MODEL_VERSION)
    r = client.post("/api/redact", json={"text": "Pt seen 05/03/2024.", "system": "regex"})
    assert r.status_code == 200
    assert r.json()["model_version"] == MODEL_VERSION

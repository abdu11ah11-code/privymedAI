"""Plan 005 acceptance tests: institute datasets (synthetic only), file library, saved items
and access requests. All against the real FastAPI app with a temporary database and files dir."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from privymed.api import app as api
from privymed.api import auth_routes
from privymed.api.accounts import ROLES, AccountStore
from privymed.api.library import MAX_FILE_BYTES, uploads_enabled

PW = "correct horse battery"
NOTE = "Pt Zarina Qadeer seen 05/03/2024. Call 0300-1234567.\n"
SECRET_NAME = "zarina-qadeer-notes.txt"
DS = {
    "title": "Synthetic cardiology discharge notes",
    "summary": "Invented discharge notes generated for de-identification testing.",
    "specialty": "Cardiology",
    "access": "request",
}


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[AccountStore]:
    monkeypatch.setenv("PRIVYMED_FILES", str(tmp_path / "files"))
    s = AccountStore(tmp_path / "accounts.db")
    a = s.create_institute("Margalla Teaching Hospital")
    b = s.create_institute("Indus Valley Clinic")
    for role in ROLES:
        s.create_user(a, role, PW, role)
        s.create_user(b, f"b{role}", PW, role)
    auth_routes.set_store(s)
    auth_routes.limiter.failures.clear()
    yield s
    auth_routes.set_store(None)
    s.close()


@pytest.fixture
def client(db: AccountStore, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("PRIVYMED_WARMUP", "0")
    with TestClient(api.app, raise_server_exceptions=False) as c:
        yield c


def sign_in(client: TestClient, who: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"username": who, "password": PW})
    assert r.status_code == 200, r.text
    return {"x-csrf-token": r.json()["csrf"]}


def make_dataset(client: TestClient, h: dict[str, str], publish: bool = True, **kw: str) -> int:
    r = client.post("/api/library/datasets", json={**DS, **kw}, headers=h)
    assert r.status_code == 200, r.text
    ds = int(r.json()["id"])
    url = f"/api/library/datasets/{ds}/files"
    up = client.post(url, content=NOTE.encode(), headers={**h, "x-file-name": "notes.txt"})
    assert up.status_code == 200, up.text
    if publish:
        p = client.post(f"/api/library/datasets/{ds}/publish", json={"synthetic": True}, headers=h)
        assert p.status_code == 200, p.text
    return ds


def file_id(client: TestClient, ds: int) -> int:
    return int(client.get(f"/api/library/datasets/{ds}").json()["file_list"][0]["id"])


# ------------------------------------------------------------------ permissions
@pytest.mark.parametrize("role", ROLES)
def test_only_owners_and_admins_manage(client: TestClient, role: str) -> None:
    h = sign_in(client, role)
    r = client.post("/api/library/datasets", json=DS, headers=h)
    assert r.status_code == (200 if role in ("owner", "admin") else 403)
    assert client.get("/api/library/files").status_code == (
        200 if role in ("owner", "admin") else 403
    )
    assert client.get("/api/library/browse").status_code == 200  # every role browses


def test_anonymous_and_csrf(client: TestClient) -> None:
    assert client.get("/api/library/browse").status_code == 401
    sign_in(client, "owner")
    assert client.post("/api/library/datasets", json=DS).status_code == 403  # no CSRF header


# ------------------------------------------------------------------ visibility and publishing
def test_drafts_are_private_and_publish_needs_files_and_declaration(client: TestClient) -> None:
    h = sign_in(client, "owner")
    ds = int(client.post("/api/library/datasets", json=DS, headers=h).json()["id"])
    r = client.post(f"/api/library/datasets/{ds}/publish", json={"synthetic": True}, headers=h)
    assert r.status_code == 422 and "file" in r.json()["detail"]
    url = f"/api/library/datasets/{ds}/files"
    client.post(url, content=b"synthetic text", headers={**h, "x-file-name": "a.txt"})
    r = client.post(f"/api/library/datasets/{ds}/publish", json={"synthetic": False}, headers=h)
    assert r.status_code == 422 and "synthetic" in r.json()["detail"]
    # Another institute cannot see the draft, and cannot tell it exists.
    sign_in(client, "bresearcher")
    assert client.get(f"/api/library/datasets/{ds}").status_code == 404
    assert client.get("/api/library/browse").json()["total"] == 0
    # Neither can a non-manager of the same institute.
    sign_in(client, "researcher")
    assert client.get(f"/api/library/datasets/{ds}").status_code == 404
    h = sign_in(client, "owner")
    client.post(f"/api/library/datasets/{ds}/publish", json={"synthetic": True}, headers=h)
    detail = client.get(f"/api/library/datasets/{ds}").json()
    assert detail["status"] == "published" and detail["declared"]["by"] == "owner"
    sign_in(client, "bresearcher")
    assert client.get("/api/library/browse").json()["total"] == 1


def test_browse_filters_and_search(client: TestClient) -> None:
    h = sign_in(client, "owner")
    make_dataset(client, h)
    make_dataset(
        client, h, title="Synthetic oncology referrals", specialty="Oncology", access="open"
    )
    sign_in(client, "bresearcher")
    browse = client.get
    assert browse("/api/library/browse").json()["total"] == 2
    assert browse("/api/library/browse", params={"specialty": "Oncology"}).json()["total"] == 1
    assert browse("/api/library/browse", params={"access": "open"}).json()["total"] == 1
    assert browse("/api/library/browse", params={"q": "referral"}).json()["total"] == 1
    assert browse("/api/library/browse", params={"q": "100%_"}).json()["total"] == 0
    assert browse("/api/library/browse", params={"kind": "csv"}).json()["total"] == 0
    titles = [
        d["title"] for d in browse("/api/library/browse", params={"sort": "title"}).json()["items"]
    ]
    assert titles == sorted(titles, key=str.lower)


# ------------------------------------------------------------------ files
@pytest.mark.parametrize(
    ("name", "body", "detail"),
    [
        ("notes.exe", b"x", "only .txt"),
        ("../etc/passwd.txt", b"x", "file name"),
        ("notes.txt", b"", "empty"),
        ("notes.txt", b"\xff\xfe\x00", "UTF-8"),
        ("notes.txt", b"a\x00b", "NUL"),
        ("data.json", b"{not json", "JSON"),
        ("data.jsonl", b'{"a": 1}\n{oops', "JSONL"),
    ],
)
def test_upload_validation(client: TestClient, name: str, body: bytes, detail: str) -> None:
    h = sign_in(client, "owner")
    ds = int(client.post("/api/library/datasets", json=DS, headers=h).json()["id"])
    r = client.post(
        f"/api/library/datasets/{ds}/files", content=body, headers={**h, "x-file-name": name}
    )
    assert r.status_code == 422 and detail in r.json()["detail"], r.text
    assert name not in r.text


def test_upload_size_limit_and_duplicates(client: TestClient) -> None:
    h = sign_in(client, "owner")
    ds = int(client.post("/api/library/datasets", json=DS, headers=h).json()["id"])
    big = b"a" * (MAX_FILE_BYTES + 1)
    r = client.post(
        f"/api/library/datasets/{ds}/files", content=big, headers={**h, "x-file-name": "big.txt"}
    )
    assert r.status_code == 413
    ok = b"a" * (MAX_FILE_BYTES - 10)  # larger than a redaction body, within the upload limit
    url = f"/api/library/datasets/{ds}/files"
    assert client.post(url, content=ok, headers={**h, "x-file-name": "ok.txt"}).status_code == 200
    r = client.post(url, content=b"again", headers={**h, "x-file-name": "ok.txt"})
    assert r.status_code == 422 and "already" in r.json()["detail"]
    # The large body is accepted only on the upload path.
    big_redact = client.post(
        "/api/redact", content=ok, headers={**h, "content-type": "application/json"}
    )
    assert big_redact.status_code == 413


def test_other_institute_cannot_upload_or_delete(client: TestClient) -> None:
    h = sign_in(client, "owner")
    ds = make_dataset(client, h)
    fid = file_id(client, ds)
    hb = sign_in(client, "bowner")
    r = client.post(
        f"/api/library/datasets/{ds}/files", content=b"x", headers={**hb, "x-file-name": "x.txt"}
    )
    assert r.status_code == 404
    assert client.post("/api/library/files/delete", json={"ids": [fid]}, headers=hb).json() == {
        "deleted": 0
    }
    assert client.delete(f"/api/library/datasets/{ds}", headers=hb).status_code == 404


def test_library_and_bulk_delete(client: TestClient, db: AccountStore, tmp_path: Path) -> None:
    h = sign_in(client, "admin")
    ds = make_dataset(client, h)
    url = f"/api/library/datasets/{ds}/files"
    client.post(url, content=b"id,text\n1,hello\n", headers={**h, "x-file-name": "rows.csv"})
    lib = client.get("/api/library/files").json()
    assert lib["total"] == 2 and lib["used_bytes"] == len(NOTE.encode()) + 16
    assert client.get("/api/library/files", params={"kind": "csv"}).json()["total"] == 1
    ids = [f["id"] for f in lib["items"]]
    assert all((tmp_path / "files" / f"{i}.bin").is_file() for i in ids)
    r = client.post("/api/library/files/delete", json={"ids": ids}, headers=h)
    assert r.json() == {"deleted": 2}
    assert not any((tmp_path / "files" / f"{i}.bin").exists() for i in ids)
    # A published dataset with no files goes back to draft.
    assert client.get(f"/api/library/datasets/{ds}").json()["status"] == "draft"
    actions = [
        e["action"] for e in db.admin_events(db.institute_id("Margalla Teaching Hospital") or 0)
    ]
    assert actions.count("file_deleted") == 2 and "dataset_published" in actions


# ------------------------------------------------------------------ downloads and requests
def test_download_rules_and_access_request_flow(client: TestClient) -> None:
    h = sign_in(client, "owner")
    ds = make_dataset(client, h)  # access: request
    fid = file_id(client, ds)
    own = client.get(f"/api/library/files/{fid}/download")
    assert own.status_code == 200 and own.content == NOTE.encode()
    assert own.headers["content-type"] == "application/octet-stream"
    assert own.headers["content-disposition"].startswith("attachment;")

    hb = sign_in(client, "bresearcher")
    assert client.get(f"/api/library/files/{fid}/download").status_code == 404
    assert client.get(f"/api/library/datasets/{ds}").json()["access_state"] == "none"
    r = client.post(f"/api/library/datasets/{ds}/requests", json={"reason": "short"}, headers=hb)
    assert r.status_code == 422
    reason = {"reason": "Benchmarking a de-identification model on synthetic notes."}
    rid = client.post(f"/api/library/datasets/{ds}/requests", json=reason, headers=hb).json()["id"]
    again = client.post(f"/api/library/datasets/{ds}/requests", json=reason, headers=hb)
    assert again.status_code == 422
    assert client.get(f"/api/library/datasets/{ds}").json()["access_state"] == "pending"

    # Only the owning institute's managers decide.
    hbo = sign_in(client, "bowner")
    decide = f"/api/library/requests/{rid}/decide"
    assert client.post(decide, json={"approve": True}, headers=hbo).status_code == 404
    sign_in(client, "reviewer")
    assert client.get("/api/library/requests/incoming").status_code == 403
    h = sign_in(client, "admin")
    incoming = client.get("/api/library/requests/incoming", params={"status": "pending"}).json()
    assert [r["requester"] for r in incoming] == ["bresearcher"]
    assert client.post(decide, json={"approve": True}, headers=h).status_code == 200
    assert client.post(decide, json={"approve": False}, headers=h).status_code == 422

    sign_in(client, "bresearcher")
    assert client.get(f"/api/library/files/{fid}/download").status_code == 200
    mine = client.get("/api/library/requests/mine").json()
    assert mine[0]["status"] == "approved"


def test_viewer_cannot_request_and_open_access_needs_no_request(client: TestClient) -> None:
    h = sign_in(client, "owner")
    ds = make_dataset(client, h, access="open")
    fid = file_id(client, ds)
    hv = sign_in(client, "bviewer")
    reason = {"reason": "Benchmarking a de-identification model on synthetic notes."}
    r = client.post(f"/api/library/datasets/{ds}/requests", json=reason, headers=hv)
    assert r.status_code == 403
    assert client.get(f"/api/library/files/{fid}/download").status_code == 200


def test_withdraw(client: TestClient) -> None:
    h = sign_in(client, "owner")
    ds = make_dataset(client, h)
    hb = sign_in(client, "bresearcher")
    reason = {"reason": "Benchmarking a de-identification model on synthetic notes."}
    rid = client.post(f"/api/library/datasets/{ds}/requests", json=reason, headers=hb).json()["id"]
    assert client.post(f"/api/library/requests/{rid}/withdraw", headers=hb).status_code == 200
    assert client.get(f"/api/library/datasets/{ds}").json()["access_state"] == "none"
    assert client.post(f"/api/library/requests/{rid}/withdraw", headers=hb).status_code == 422


# ------------------------------------------------------------------ saved items
def test_saved_items(client: TestClient) -> None:
    h = sign_in(client, "owner")
    ds = make_dataset(client, h)
    draft = make_dataset(client, h, publish=False, title="Draft set")
    hb = sign_in(client, "bviewer")
    assert client.put(f"/api/library/saved/{ds}", headers=hb).status_code == 200
    assert client.put(f"/api/library/saved/{draft}", headers=hb).status_code == 404
    saved = client.get("/api/library/saved").json()
    assert [d["id"] for d in saved] == [ds] and saved[0]["saved"] is True
    client.delete(f"/api/library/saved/{ds}", headers=hb)
    assert client.get("/api/library/saved").json() == []


# ------------------------------------------------------------------ privacy of logs
def test_file_names_and_contents_never_logged(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    h = sign_in(client, "owner")
    ds = int(client.post("/api/library/datasets", json=DS, headers=h).json()["id"])
    url = f"/api/library/datasets/{ds}/files"
    client.post(url, content=NOTE.encode(), headers={**h, "x-file-name": SECRET_NAME})
    client.post(url, content=b'{"Zarina": ', headers={**h, "x-file-name": "bad.json"})
    fid = file_id(client, ds)
    client.get(f"/api/library/files/{fid}/download")
    # Server loggers only: httpx (the test client) logs its own URLs, query string included.
    server = [r for r in caplog.records if r.name.startswith(("privymed", "uvicorn", "fastapi"))]
    logged = "\n".join(r.getMessage() for r in server)
    assert "file uploaded" in logged
    for secret in ("zarina", "Zarina", "Qadeer", "0300-1234567", SECRET_NAME):
        assert secret not in logged
    assert DS["title"] not in logged


# ------------------------------------------------------------------ review P005 fixes
def test_new_files_unpublish_until_declared_again(client: TestClient) -> None:
    h = sign_in(client, "owner")
    ds = make_dataset(client, h)
    r = client.post(
        f"/api/library/datasets/{ds}/files",
        content=b"more synthetic text",
        headers={**h, "x-file-name": "more.txt"},
    )
    assert r.status_code == 200
    assert client.get(f"/api/library/datasets/{ds}").json()["status"] == "draft"
    sign_in(client, "bresearcher")
    assert client.get(f"/api/library/datasets/{ds}").status_code == 404


def test_hostile_parameters_are_422_not_500(client: TestClient) -> None:
    h = sign_in(client, "owner")
    assert client.get("/api/library/browse", params={"page": 10**30}).status_code == 422
    assert client.get("/api/library/datasets/99999999999999999999999").status_code == 422
    r = client.post("/api/library/files/delete", json={"ids": [10**30]}, headers=h)
    assert r.status_code == 422
    ds = int(client.post("/api/library/datasets", json=DS, headers=h).json()["id"])
    deep = b"[" * 100_000 + b"]" * 100_000
    r = client.post(
        f"/api/library/datasets/{ds}/files", content=deep, headers={**h, "x-file-name": "deep.json"}
    )
    assert r.status_code == 422


def test_jsonl_allows_line_separator_inside_strings(client: TestClient) -> None:
    h = sign_in(client, "owner")
    ds = int(client.post("/api/library/datasets", json=DS, headers=h).json()["id"])
    body = json.dumps({"text": "a\u2028b"}, ensure_ascii=False).encode() + b"\n"  # raw U+2028
    assert "\u2028".encode() in body
    url = f"/api/library/datasets/{ds}/files"
    r = client.post(url, content=body, headers={**h, "x-file-name": "sep.jsonl"})
    assert r.status_code == 200, r.text


# ------------------------------------------------------------------ launch plan 1.5
@pytest.mark.parametrize("value", ["0", "false", "FALSE", "off", "Off", "no", " NO "])
def test_uploads_off_values(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("PRIVYMED_UPLOADS", value)
    assert not uploads_enabled()


@pytest.mark.parametrize("value", [None, "1", "true", "on", "yes"])
def test_uploads_on_values(monkeypatch: pytest.MonkeyPatch, value: str | None) -> None:
    if value is None:
        monkeypatch.delenv("PRIVYMED_UPLOADS", raising=False)
    else:
        monkeypatch.setenv("PRIVYMED_UPLOADS", value)
    assert uploads_enabled()


def test_dockerfile_turns_uploads_off() -> None:
    dockerfile = (Path(__file__).resolve().parents[1] / "Dockerfile").read_text(encoding="utf8")
    assert "PRIVYMED_UPLOADS=0" in dockerfile


def test_uploads_can_be_turned_off(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    h = sign_in(client, "owner")
    assert client.get("/api/me").json()["uploads"] is True
    ds = make_dataset(client, h)
    fid = file_id(client, ds)
    monkeypatch.setenv("PRIVYMED_UPLOADS", "0")
    assert client.get("/api/me").json()["uploads"] is False
    r = client.post("/api/library/datasets", json=DS, headers=h)
    assert r.status_code == 403 and "turned off" in r.json()["detail"]
    up = client.post(
        f"/api/library/datasets/{ds}/files",
        content=NOTE.encode(),
        headers={**h, "x-file-name": "more.txt"},
    )
    assert up.status_code == 403
    # Existing data stays usable: browse, download, delete.
    assert client.get("/api/library/browse").json()["total"] == 1
    assert client.get(f"/api/library/files/{fid}/download").status_code == 200
    r = client.post("/api/library/files/delete", json={"ids": [fid]}, headers=h)
    assert r.status_code == 200

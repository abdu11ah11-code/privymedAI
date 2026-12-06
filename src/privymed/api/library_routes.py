"""Institute dataset endpoints (plan 005, server app only). Synthetic data only.

All under /api/library and all need a session (state changes also need X-CSRF-Token):
  GET    /browse                      datasets visible to the user; q, specialty, institute,
                                      kind, access, sort, page, mine
  POST   /datasets                    (manage_datasets) {title, summary, specialty, access}
  GET    /datasets/{id}               detail, files, the user's access state
  PATCH  /datasets/{id}               (manage_datasets, own institute)
  POST   /datasets/{id}/publish       (manage_datasets) {synthetic: true}
  POST   /datasets/{id}/unpublish     (manage_datasets)
  DELETE /datasets/{id}               (manage_datasets)
  POST   /datasets/{id}/files         (manage_datasets) raw file body, at most 2 MB; the
                                      name percent-encoded in the X-File-Name header
  GET    /files                       (manage_datasets) the institute's file library
  POST   /files/delete                (manage_datasets) {ids: [...]}
  GET    /files/{id}/download         own institute, open access, or an approved request
  GET    /saved                       PUT/DELETE /saved/{dataset_id}
  POST   /datasets/{id}/requests      (request_access) {reason}
  GET    /requests/mine               POST /requests/{id}/withdraw
  GET    /requests/incoming?status=   (decide_requests)   POST /requests/{id}/decide {approve}

Anything the user may not see answers 404, so ids of other institutes' drafts are not
revealed. File names travel in a header, never in a URL, and are never logged.

With PRIVYMED_UPLOADS=0, POST /datasets and POST /datasets/{id}/files answer 403.
"""

from __future__ import annotations

from typing import Annotated, Any
from urllib.parse import quote, unquote

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from privymed.api.accounts import AccountError, User
from privymed.api.auth_routes import requires, signed_in, store
from privymed.api.library import MAX_FILE_BYTES, Library, NotFoundError, uploads_enabled
from privymed.logging_utils import get_logger

log = get_logger(__name__)
router = APIRouter(prefix="/api/library")
NOT_FOUND = "not found"
MAX_ID = 2**62  # SQLite integers; larger values would raise OverflowError (review P005-L1)
DatasetId = Annotated[int, Path(ge=1, le=MAX_ID)]
FileId = Annotated[int, Path(ge=1, le=MAX_ID)]
RequestId = Annotated[int, Path(ge=1, le=MAX_ID)]
Page = Annotated[int, Query(ge=1, le=10_000)]
OptionalId = Annotated[int | None, Query(ge=1, le=MAX_ID)]


def lib() -> Library:
    return Library.for_store(store())


def _uploads_on() -> None:
    if not uploads_enabled():
        raise HTTPException(403, "dataset uploads are turned off on this server")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DatasetIn(_Strict):
    title: str = Field(max_length=500)
    summary: str = Field(max_length=4_000)
    specialty: str = Field(max_length=100)
    access: str = Field(max_length=20)


class DatasetPatch(_Strict):
    title: str | None = Field(default=None, max_length=500)
    summary: str | None = Field(default=None, max_length=4_000)
    specialty: str | None = Field(default=None, max_length=100)
    access: str | None = Field(default=None, max_length=20)


class PublishIn(_Strict):
    synthetic: bool


class IdsIn(_Strict):
    ids: list[Annotated[int, Field(ge=1, le=MAX_ID)]] = Field(max_length=500)


class ReasonIn(_Strict):
    reason: str = Field(max_length=2_000)


class DecideIn(_Strict):
    approve: bool


def _call(fn: Any, *args: Any) -> Any:
    try:
        return fn(*args)
    except NotFoundError:
        raise HTTPException(404, NOT_FOUND) from None
    except AccountError as e:
        raise HTTPException(422, str(e)) from None


@router.get("/browse")
def browse(
    q: str = "",
    specialty: str = "",
    institute: OptionalId = None,
    kind: str = "",
    access: str = "",
    sort: str = "recent",
    page: Page = 1,
    mine: bool = False,
    user: User = Depends(signed_in),  # noqa: B008
) -> dict[str, Any]:
    return lib().browse(user, q, specialty, institute, kind, access, sort, page, mine)


@router.post("/datasets")
def create(body: DatasetIn, user: User = Depends(requires("manage_datasets"))) -> dict[str, int]:  # noqa: B008
    _uploads_on()
    dataset_id = _call(lib().create, user, body.title, body.summary, body.specialty, body.access)
    log.info("dataset created id=%d institute=%d", dataset_id, user.institute_id)
    return {"id": dataset_id}


@router.get("/datasets/{dataset_id}")
def detail(dataset_id: DatasetId, user: User = Depends(signed_in)) -> dict[str, Any]:  # noqa: B008
    return dict(_call(lib().detail, user, dataset_id))


@router.patch("/datasets/{dataset_id}")
def update(
    dataset_id: DatasetId,
    body: DatasetPatch,
    user: User = Depends(requires("manage_datasets")),  # noqa: B008
) -> dict[str, bool]:
    _call(lib().update, user, dataset_id, body.model_dump(exclude_none=True))
    return {"ok": True}


@router.post("/datasets/{dataset_id}/publish")
def publish(
    dataset_id: DatasetId,
    body: PublishIn,
    user: User = Depends(requires("manage_datasets")),  # noqa: B008
) -> dict[str, bool]:
    _call(lib().publish, user, dataset_id, body.synthetic)
    log.info("dataset published id=%d", dataset_id)
    return {"ok": True}


@router.post("/datasets/{dataset_id}/unpublish")
def unpublish(
    dataset_id: DatasetId,
    user: User = Depends(requires("manage_datasets")),  # noqa: B008
) -> dict[str, bool]:
    _call(lib().unpublish, user, dataset_id)
    return {"ok": True}


@router.delete("/datasets/{dataset_id}")
def delete(
    dataset_id: DatasetId,
    user: User = Depends(requires("manage_datasets")),  # noqa: B008
) -> dict[str, bool]:
    _call(lib().delete, user, dataset_id)
    log.info("dataset deleted id=%d", dataset_id)
    return {"ok": True}


@router.post("/datasets/{dataset_id}/files")
async def upload(
    dataset_id: DatasetId,
    request: Request,
    user: User = Depends(requires("manage_datasets")),  # noqa: B008
) -> dict[str, int]:
    _uploads_on()
    # The name travels percent-encoded in a header, so no proxy access log records it in a URL.
    name = unquote(request.headers.get("x-file-name", ""))[:200]
    data = await request.body()  # bounded by PrivacyGuard (UPLOAD_BODY_BYTES)
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(413, "a file can be at most 2 MB")
    # Parsing, hashing and the disk write are blocking: keep them off the event loop.
    file_id = await run_in_threadpool(_call, lib().add_file, user, dataset_id, name, data)
    log.info("file uploaded id=%d dataset=%d bytes=%d", file_id, dataset_id, len(data))
    return {"id": file_id}


@router.get("/files")
def files(
    q: str = "",
    kind: str = "",
    dataset: OptionalId = None,
    page: Page = 1,
    user: User = Depends(requires("manage_datasets")),  # noqa: B008
) -> dict[str, Any]:
    return dict(_call(lib().library, user, q, kind, dataset, page))


@router.post("/files/delete")
def delete_files(body: IdsIn, user: User = Depends(requires("manage_datasets"))) -> dict[str, int]:  # noqa: B008
    n = _call(lib().delete_files, user, body.ids)
    log.info("files deleted count=%d", n)
    return {"deleted": n}


@router.get("/files/{file_id}/download")
def download(file_id: FileId, user: User = Depends(signed_in)) -> FileResponse:  # noqa: B008
    name, path = _call(lib().file_for_download, user, file_id)
    if not path.is_file():
        raise HTTPException(404, NOT_FOUND)
    log.info("file downloaded id=%d user_id=%d", file_id, user.id)
    return FileResponse(
        path,
        media_type="application/octet-stream",
        headers={"content-disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )


@router.get("/saved")
def saved(user: User = Depends(signed_in)) -> list[dict[str, Any]]:  # noqa: B008
    return lib().saved(user)


@router.put("/saved/{dataset_id}")
def save(dataset_id: DatasetId, user: User = Depends(signed_in)) -> dict[str, bool]:  # noqa: B008
    _call(lib().save, user, dataset_id, True)
    return {"saved": True}


@router.delete("/saved/{dataset_id}")
def unsave(dataset_id: DatasetId, user: User = Depends(signed_in)) -> dict[str, bool]:  # noqa: B008
    _call(lib().save, user, dataset_id, False)
    return {"saved": False}


@router.post("/datasets/{dataset_id}/requests")
def request_access(
    dataset_id: DatasetId,
    body: ReasonIn,
    user: User = Depends(requires("request_access")),  # noqa: B008
) -> dict[str, int]:
    rid = _call(lib().request_access, user, dataset_id, body.reason)
    log.info("access requested id=%d dataset=%d", rid, dataset_id)
    return {"id": rid}


@router.get("/requests/mine")
def my_requests(user: User = Depends(signed_in)) -> list[dict[str, Any]]:  # noqa: B008
    return lib().my_requests(user)


@router.post("/requests/{request_id}/withdraw")
def withdraw(request_id: RequestId, user: User = Depends(signed_in)) -> dict[str, bool]:  # noqa: B008
    _call(lib().withdraw, user, request_id)
    return {"ok": True}


@router.get("/requests/incoming")
def incoming(
    status: str = "",
    user: User = Depends(requires("decide_requests")),  # noqa: B008
) -> list[dict[str, Any]]:
    return list(_call(lib().incoming, user, status))


@router.post("/requests/{request_id}/decide")
def decide(
    request_id: RequestId,
    body: DecideIn,
    user: User = Depends(requires("decide_requests")),  # noqa: B008
) -> dict[str, bool]:
    _call(lib().decide, user, request_id, body.approve)
    log.info("access request decided id=%d approve=%s", request_id, body.approve)
    return {"ok": True}

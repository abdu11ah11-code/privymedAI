"""Download routes for the synthetic dataset catalog (plan 003, Part B).

Only open splits (train, dev) can be downloaded, and only while the file on disk still
matches its frozen manifest hash; the rules live in ``privymed.catalog``. A request names a
dataset id, never a path.

Access: the data is synthetic, so the routes are public on the demo. With
``PRIVYMED_REQUIRE_LOGIN=1`` (institute deployments) nothing is served anonymously, matching
``/api/redact``: anonymous callers get an empty availability list and 401 on download.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request
from fastapi import Path as PathParam
from fastapi.responses import FileResponse

from privymed import catalog
from privymed.api import auth_routes
from privymed.config import find_repo_root

router = APIRouter()


def data_root() -> Path | None:
    """The repository root holding ``data/``, or None (e.g. an installed wheel without data)."""
    try:
        return find_repo_root()
    except FileNotFoundError:
        return None


def _allowed(request: Request) -> bool:
    if os.environ.get("PRIVYMED_REQUIRE_LOGIN", "0") != "1":
        return True
    sess = auth_routes.session_of(request)
    return sess is not None and not sess[0].must_change_password


@router.get("/api/datasets/available")
def available(request: Request) -> dict[str, list[str]]:
    """Which open datasets this server can serve (deployments without data serve none)."""
    root = data_root()
    if root is None or not _allowed(request):
        return {"downloadable": []}
    return {"downloadable": catalog.available_downloads(root)}


@router.get(
    "/api/datasets/{dataset_id}/download",
    responses={401: {"description": "sign-in required"}, 404: {"description": "not servable"}},
)
def download_dataset(
    request: Request,
    dataset_id: Annotated[str, PathParam(pattern=r"^[A-Za-z0-9_-]{1,64}$")],
) -> FileResponse:
    """Stream an open dataset's JSONL file after re-checking its manifest hash."""
    if not _allowed(request):
        raise HTTPException(401, "sign in required")
    root = data_root()
    path = catalog.downloadable_file(root, dataset_id) if root is not None else None
    if path is None:
        raise HTTPException(404, "this dataset cannot be downloaded from this server")
    filename = f"privymed-{dataset_id}.jsonl"
    return FileResponse(path, media_type="application/x-ndjson", filename=filename)

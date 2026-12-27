"""Institute datasets (plan 005): datasets, their files, saved items and access requests.

Synthetic data only: an owner or admin declares each dataset synthetic before it is published,
and the declaration (who, when) is stored. The app cannot verify the claim; docs/WEB.md and
the Security page say so.

Unlike the redaction tool, this part *stores* text: uploaded files are written to
``files_dir`` under their numeric id (never their name, so names cannot reach the file
system). File names and contents are never logged.

Uploads can be turned off with ``PRIVYMED_UPLOADS=0`` (launch plan task 1.5; recommended for
institute deployments): no new datasets or files, while existing ones can still be browsed,
downloaded and deleted.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from privymed.api.accounts import AccountError, AccountStore, User
from privymed.logging_utils import get_logger

log = get_logger(__name__)

KINDS = ("txt", "csv", "jsonl", "json")
MAX_FILE_BYTES = 2_000_000  # "2 MB" in the UI's decimal units
MAX_FILES_PER_DATASET = 50
MAX_INSTITUTE_BYTES = 200_000_000
MAX_NAME = 100
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._()-]*$")


def uploads_enabled() -> bool:
    """``PRIVYMED_UPLOADS`` = 0, false, off or no (any case, spaces ignored) turns dataset
    uploads off; default on (the demo). The Dockerfile (on-premises install) sets it to 0."""
    value = os.environ.get("PRIVYMED_UPLOADS", "1").strip().lower()
    return value not in ("0", "false", "off", "no")


SPECIALTIES = (
    "Cardiology", "Emergency medicine", "Endocrinology", "General medicine", "Neurology",
    "Obstetrics", "Oncology", "Paediatrics", "Psychiatry", "Radiology", "Respiratory",
    "Surgery", "Other",
)  # fmt: skip
ACCESS = ("open", "request")
SORTS = ("recent", "title", "size")
PAGE_SIZE = 20
MAX_REASON = 500


class NotFoundError(LookupError):
    """The dataset, file or request does not exist *for this user* (never says which)."""


def _now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def clean_text(value: str, field: str, lo: int, hi: int) -> str:
    """``value`` with runs of whitespace collapsed to one space; AccountError unless it has
    ``lo`` to ``hi`` characters. The message names ``field``, never the value."""
    value = " ".join(value.split())
    if not lo <= len(value) <= hi:
        raise AccountError(f"{field} must be {lo}-{hi} characters")
    return value


def check_name(name: str) -> tuple[str, str]:
    """A safe display name and its kind, from the extension. Raises AccountError."""
    name = name.strip()
    if not 1 <= len(name) <= MAX_NAME or not NAME.match(name) or ".." in name:
        raise AccountError(
            f"file name: up to {MAX_NAME} letters, digits, spaces and . _ ( ) -, "
            "starting with a letter or digit"
        )
    kind = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if kind not in KINDS:
        raise AccountError("only .txt, .csv, .jsonl and .json files are accepted")
    return name, kind


def check_content(data: bytes, kind: str) -> None:
    """UTF-8 text in the declared format. Messages never echo the content."""
    if not data:
        raise AccountError("the file is empty")
    if len(data) > MAX_FILE_BYTES:
        raise AccountError("a file can be at most 2 MB")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise AccountError("the file is not UTF-8 text") from None
    if "\x00" in text:
        raise AccountError("the file contains NUL bytes, so it is not a text file")
    try:
        if kind == "json":
            json.loads(text)
        elif kind == "jsonl":
            for line in text.split("\n"):  # not splitlines(): U+2028 is valid inside JSON
                if line.strip():
                    json.loads(line)
        elif kind == "csv":
            csv.field_size_limit(max(csv.field_size_limit(), MAX_FILE_BYTES))
            rows = list(csv.reader(io.StringIO(text)))
            if not rows:
                raise AccountError("the CSV file has no rows")
    except (json.JSONDecodeError, csv.Error, RecursionError):
        raise AccountError(f"the file is not valid {kind.upper()}") from None


@dataclass(frozen=True)
class Library:
    """Datasets, files, saved items and access requests of every institute in ``store``.

    File bytes live in ``files_dir`` under their numeric id. A dataset another user may not
    see raises NotFoundError, the same as one that does not exist.
    """

    store: AccountStore
    files_dir: Path

    @classmethod
    def for_store(cls, store: AccountStore) -> Library:
        """A library for ``store``, with files in ``PRIVYMED_FILES`` or ``files/`` beside its
        database."""
        default = store.path.parent / "files"
        return cls(store, Path(os.environ.get("PRIVYMED_FILES") or default))

    # ---------------------------------------------------------------- helpers
    def _q(self, sql: str, args: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        return self.store._q(sql, args)

    def _x(self, sql: str, args: tuple[Any, ...] = ()) -> int:
        return self.store._x(sql, args)

    def _path(self, file_id: int) -> Path:
        return self.files_dir / f"{int(file_id)}.bin"

    def _unlink(self, file_id: int) -> None:
        """Remove a stored file; a file still open elsewhere (Windows) is logged by id and left
        for ``privymed-admin``-style cleanup instead of failing the request (review P005-M1)."""
        try:
            self._path(file_id).unlink(missing_ok=True)
        except OSError as e:
            log.warning("could not remove stored file id=%d (%s)", file_id, type(e).__name__)

    def _row(self, dataset_id: int) -> sqlite3.Row:
        rows = self._q("SELECT * FROM datasets WHERE id = ?", (dataset_id,))
        if not rows:
            raise NotFoundError
        return rows[0]

    def _visible(self, user: User, row: sqlite3.Row) -> bool:
        return row["status"] == "published" or (
            row["institute_id"] == user.institute_id and user.can("manage_datasets")
        )

    def _managed(self, user: User, dataset_id: int) -> sqlite3.Row:
        """A dataset of the user's own institute, for managers; NotFoundError otherwise."""
        row = self._row(dataset_id)
        if row["institute_id"] != user.institute_id or not user.can("manage_datasets"):
            raise NotFoundError
        return row

    def access_state(self, user: User, row: sqlite3.Row) -> str:
        """own | open | approved | pending | rejected | none"""
        if row["institute_id"] == user.institute_id:
            return "own"
        if row["access"] == "open":
            return "open"
        req = self._q(
            "SELECT status FROM access_requests WHERE dataset_id = ? AND user_id = ? "
            "AND status != 'withdrawn' ORDER BY id DESC LIMIT 1",
            (row["id"], user.id),
        )
        return str(req[0]["status"]) if req else "none"

    def can_download(self, user: User, row: sqlite3.Row) -> bool:
        """Own institute's datasets always; others only when published and open or approved."""
        if row["institute_id"] == user.institute_id:
            return True
        return row["status"] == "published" and self.access_state(user, row) in (
            "open",
            "approved",
        )

    def _summary(self, user: User, row: sqlite3.Row) -> dict[str, Any]:
        stats = self._q(
            "SELECT COUNT(*) AS n, COALESCE(SUM(size), 0) AS bytes, "
            "GROUP_CONCAT(DISTINCT kind) AS kinds FROM dataset_files WHERE dataset_id = ?",
            (row["id"],),
        )[0]
        institute = self._q("SELECT name FROM institutes WHERE id = ?", (row["institute_id"],))
        saved = self._q(
            "SELECT 1 FROM saved_datasets WHERE user_id = ? AND dataset_id = ?",
            (user.id, row["id"]),
        )
        return {
            "id": row["id"],
            "title": row["title"],
            "summary": row["summary"],
            "specialty": row["specialty"],
            "access": row["access"],
            "status": row["status"],
            "institute": {"id": row["institute_id"], "name": institute[0]["name"]},
            "files": int(stats["n"]),
            "bytes": int(stats["bytes"]),
            "kinds": sorted((stats["kinds"] or "").split(",")) if stats["kinds"] else [],
            "updated": row["updated"],
            "published": row["published"],
            "saved": bool(saved),
            "access_state": self.access_state(user, row),
        }

    # ---------------------------------------------------------------- datasets
    def create(self, user: User, title: str, summary: str, specialty: str, access: str) -> int:
        """Create a draft dataset in the user's institute and return its id."""
        if specialty not in SPECIALTIES:
            raise AccountError("unknown specialty")
        if access not in ACCESS:
            raise AccountError("access must be open or request")
        now = _now()
        dataset_id = self._x(
            "INSERT INTO datasets (institute_id, title, summary, specialty, access, status, "
            "created, created_by, updated) VALUES (?, ?, ?, ?, ?, 'draft', ?, ?, ?)",
            (user.institute_id, clean_text(title, "title", 3, 120),
             clean_text(summary, "summary", 10, 1_000), specialty, access, now, user.id, now),
        )  # fmt: skip
        self.store.admin_event(user, "dataset_created", dataset_id)
        return dataset_id

    def update(self, user: User, dataset_id: int, fields: dict[str, str]) -> None:
        """Change the title, summary, specialty or access of a dataset the user manages.

        Other keys in ``fields`` are ignored; with none of these, nothing is written.
        """
        self._managed(user, dataset_id)
        sets: dict[str, str] = {}
        if "title" in fields:
            sets["title"] = clean_text(fields["title"], "title", 3, 120)
        if "summary" in fields:
            sets["summary"] = clean_text(fields["summary"], "summary", 10, 1_000)
        if "specialty" in fields:
            if fields["specialty"] not in SPECIALTIES:
                raise AccountError("unknown specialty")
            sets["specialty"] = fields["specialty"]
        if "access" in fields:
            if fields["access"] not in ACCESS:
                raise AccountError("access must be open or request")
            sets["access"] = fields["access"]
        if not sets:
            return
        cols = ", ".join(f"{k} = ?" for k in sets)  # keys from the fixed list above
        self._x(f"UPDATE datasets SET {cols}, updated = ? WHERE id = ?",
                (*sets.values(), _now(), dataset_id))  # fmt: skip
        self.store.admin_event(user, "dataset_updated", dataset_id)

    def publish(self, user: User, dataset_id: int, synthetic: bool) -> None:
        """Publish a dataset that has files, recording who declared it synthetic and when."""
        self._managed(user, dataset_id)
        if not synthetic:
            raise AccountError("confirm that every file is synthetic before publishing")
        if not self._q("SELECT 1 FROM dataset_files WHERE dataset_id = ?", (dataset_id,)):
            raise AccountError("add at least one file before publishing")
        now = _now()
        self._x(
            "UPDATE datasets SET status = 'published', published = ?, declared_by = ?, "
            "declared = ?, updated = ? WHERE id = ?",
            (now, user.id, now, now, dataset_id),
        )
        self.store.admin_event(user, "dataset_published", dataset_id)

    def unpublish(self, user: User, dataset_id: int) -> None:
        """Put a published dataset back to draft."""
        self._managed(user, dataset_id)
        self._x("UPDATE datasets SET status = 'draft', updated = ? WHERE id = ?",
                (_now(), dataset_id))  # fmt: skip
        self.store.admin_event(user, "dataset_unpublished", dataset_id)

    def delete(self, user: User, dataset_id: int) -> None:
        """Delete a dataset with its files, saved items and requests, and the stored bytes."""
        self._managed(user, dataset_id)
        ids = [r["id"] for r in self._q("SELECT id FROM dataset_files WHERE dataset_id = ?",
                                        (dataset_id,))]  # fmt: skip
        self._x("DELETE FROM datasets WHERE id = ?", (dataset_id,))  # cascades the rows
        for fid in ids:
            self._unlink(fid)
        self.store.admin_event(user, "dataset_deleted", dataset_id)

    def detail(self, user: User, dataset_id: int) -> dict[str, Any]:
        """The dataset summary plus its file list, the user's rights and the synthetic
        declaration."""
        row = self._row(dataset_id)
        if not self._visible(user, row):
            raise NotFoundError
        out = self._summary(user, row)
        files = self._q(
            "SELECT id, name, kind, size, sha256, uploaded FROM dataset_files "
            "WHERE dataset_id = ? ORDER BY name",
            (dataset_id,),
        )
        out["file_list"] = [dict(f) for f in files]
        out["can_download"] = self.can_download(user, row)
        out["manage"] = row["institute_id"] == user.institute_id and user.can("manage_datasets")
        declared = self._q("SELECT username FROM users WHERE id = ?", (row["declared_by"],))
        out["declared"] = {
            "at": row["declared"],
            "by": declared[0]["username"] if declared else None,
        }
        return out

    def browse(
        self,
        user: User,
        q: str = "",
        specialty: str = "",
        institute: int | None = None,
        kind: str = "",
        access: str = "",
        sort: str = "recent",
        page: int = 1,
        mine: bool = False,
    ) -> dict[str, Any]:
        """Published datasets of every institute (plus the user's own drafts for managers)."""
        where = ["(d.status = 'published' OR (d.institute_id = ? AND ?))"]
        args: list[Any] = [user.institute_id, int(user.can("manage_datasets"))]
        if mine:
            where.append("d.institute_id = ?")
            args.append(user.institute_id)
        if q.strip():
            like = "%" + q.strip()[:100].replace("\\", "\\\\").replace("%", "\\%").replace(
                "_", "\\_") + "%"  # fmt: skip
            where.append("(d.title LIKE ? ESCAPE '\\' OR d.summary LIKE ? ESCAPE '\\' "
                         "OR i.name LIKE ? ESCAPE '\\')")  # fmt: skip
            args += [like, like, like]
        if specialty:
            where.append("d.specialty = ?")
            args.append(specialty)
        if institute is not None:
            where.append("d.institute_id = ?")
            args.append(institute)
        if kind:
            where.append("EXISTS (SELECT 1 FROM dataset_files f WHERE f.dataset_id = d.id "
                         "AND f.kind = ?)")  # fmt: skip
            args.append(kind)
        if access:
            where.append("d.access = ?")
            args.append(access)
        order = {
            "recent": "d.updated DESC, d.id DESC",
            "title": "d.title COLLATE NOCASE, d.id",
            "size": "(SELECT COALESCE(SUM(size), 0) FROM dataset_files f "
            "WHERE f.dataset_id = d.id) DESC, d.id",
        }[sort if sort in SORTS else "recent"]
        base = "FROM datasets d JOIN institutes i ON i.id = d.institute_id WHERE " + " AND ".join(
            where
        )
        total = int(self._q("SELECT COUNT(*) AS n " + base, tuple(args))[0]["n"])
        page = max(1, page)
        rows = self._q(
            f"SELECT d.* {base} ORDER BY {order} LIMIT ? OFFSET ?",
            (*args, PAGE_SIZE, (page - 1) * PAGE_SIZE),
        )
        institutes = self._q(
            "SELECT DISTINCT i.id, i.name FROM datasets d JOIN institutes i "
            "ON i.id = d.institute_id WHERE d.status = 'published' ORDER BY i.name"
        )
        return {
            "total": total,
            "page": page,
            "page_size": PAGE_SIZE,
            "items": [self._summary(user, r) for r in rows],
            "facets": {
                "specialties": list(SPECIALTIES),
                "institutes": [dict(r) for r in institutes],
                "kinds": list(KINDS),
            },
        }

    # ---------------------------------------------------------------- files
    def add_file(self, user: User, dataset_id: int, name: str, data: bytes) -> int:
        """Store one file. A published dataset goes back to draft, so new files are never
        downloadable before someone declares them synthetic again (review P005-H1)."""
        self._managed(user, dataset_id)
        name, kind = check_name(name)
        check_content(data, kind)
        self.files_dir.mkdir(parents=True, exist_ok=True)
        file_id = 0
        try:
            with self.store._transaction() as db:
                n = db.execute(
                    "SELECT COUNT(*) FROM dataset_files WHERE dataset_id = ?", (dataset_id,)
                ).fetchone()[0]
                if n >= MAX_FILES_PER_DATASET:
                    raise AccountError(f"a dataset can have at most {MAX_FILES_PER_DATASET} files")
                used = db.execute(
                    "SELECT COALESCE(SUM(size), 0) FROM dataset_files WHERE institute_id = ?",
                    (user.institute_id,),
                ).fetchone()[0]
                if used + len(data) > MAX_INSTITUTE_BYTES:
                    raise AccountError("your institute's 200 MB storage limit would be exceeded")
                try:
                    cur = db.execute(
                        "INSERT INTO dataset_files (dataset_id, institute_id, name, kind, size, "
                        "sha256, uploaded, uploaded_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (dataset_id, user.institute_id, name, kind, len(data),
                         hashlib.sha256(data).hexdigest(), _now(), user.id),
                    )  # fmt: skip
                except sqlite3.IntegrityError:
                    raise AccountError("this dataset already has a file with that name") from None
                file_id = int(cur.lastrowid or 0)
                tmp = self._path(file_id).with_suffix(".part")
                try:
                    with tmp.open("wb") as f:
                        f.write(data)
                        f.flush()
                        os.fsync(f.fileno())
                    os.replace(tmp, self._path(file_id))  # the row commits only if bytes landed
                finally:
                    tmp.unlink(missing_ok=True)
                db.execute(
                    "UPDATE datasets SET status = 'draft', updated = ? WHERE id = ?",
                    (_now(), dataset_id),
                )
        except BaseException:
            if file_id:
                self._unlink(file_id)  # the row was rolled back; do not keep its bytes
            raise
        self.store.admin_event(user, "file_uploaded", file_id)
        return file_id

    def delete_files(self, user: User, file_ids: list[int]) -> int:
        """Delete the listed files of the user's institute and return how many were deleted.

        Ids of other institutes' files are skipped. A dataset left without files goes back to
        draft.
        """
        if not user.can("manage_datasets"):
            raise NotFoundError
        deleted = 0
        for fid in sorted(set(file_ids)):
            rows = self._q("SELECT dataset_id FROM dataset_files WHERE id = ? AND institute_id = ?",
                           (fid, user.institute_id))  # fmt: skip
            if not rows:
                continue
            self._x("DELETE FROM dataset_files WHERE id = ?", (fid,))
            self._unlink(fid)
            self.store.admin_event(user, "file_deleted", fid)
            deleted += 1
            # A published dataset whose last file is gone goes back to draft.
            ds = rows[0]["dataset_id"]
            if not self._q("SELECT 1 FROM dataset_files WHERE dataset_id = ?", (ds,)):
                self._x("UPDATE datasets SET status = 'draft', updated = ? WHERE id = ?",
                        (_now(), ds))  # fmt: skip
        return deleted

    def library(
        self, user: User, q: str = "", kind: str = "", dataset: int | None = None, page: int = 1
    ) -> dict[str, Any]:
        """The institute's files (managers only)."""
        if not user.can("manage_datasets"):
            raise NotFoundError
        where = ["f.institute_id = ?"]
        args: list[Any] = [user.institute_id]
        if q.strip():
            like = "%" + q.strip()[:100].replace("\\", "\\\\").replace("%", "\\%").replace(
                "_", "\\_") + "%"  # fmt: skip
            where.append("(f.name LIKE ? ESCAPE '\\' OR d.title LIKE ? ESCAPE '\\')")
            args += [like, like]
        if kind:
            where.append("f.kind = ?")
            args.append(kind)
        if dataset is not None:
            where.append("f.dataset_id = ?")
            args.append(dataset)
        base = (
            "FROM dataset_files f JOIN datasets d ON d.id = f.dataset_id "
            "LEFT JOIN users u ON u.id = f.uploaded_by WHERE " + " AND ".join(where)
        )
        total = int(self._q("SELECT COUNT(*) AS n " + base, tuple(args))[0]["n"])
        page = max(1, page)
        rows = self._q(
            "SELECT f.id, f.name, f.kind, f.size, f.uploaded, f.dataset_id, d.title AS dataset, "
            "d.status, u.username AS uploaded_by "
            + base
            + " ORDER BY f.uploaded DESC, f.id DESC LIMIT ? OFFSET ?",
            (*args, PAGE_SIZE, (page - 1) * PAGE_SIZE),
        )
        used = self._q("SELECT COALESCE(SUM(size), 0) AS b FROM dataset_files "
                       "WHERE institute_id = ?", (user.institute_id,))[0]["b"]  # fmt: skip
        datasets = self._q("SELECT id, title, status FROM datasets WHERE institute_id = ? "
                           "ORDER BY title COLLATE NOCASE", (user.institute_id,))  # fmt: skip
        return {
            "total": total,
            "page": page,
            "page_size": PAGE_SIZE,
            "items": [dict(r) for r in rows],
            "used_bytes": int(used),
            "quota_bytes": MAX_INSTITUTE_BYTES,
            "datasets": [dict(r) for r in datasets],
        }

    def file_for_download(self, user: User, file_id: int) -> tuple[str, Path]:
        """The display name and stored path of a file the user may download."""
        rows = self._q("SELECT name, dataset_id FROM dataset_files WHERE id = ?", (file_id,))
        if not rows:
            raise NotFoundError
        ds = self._row(rows[0]["dataset_id"])
        if not self._visible(user, ds) or not self.can_download(user, ds):
            raise NotFoundError
        return str(rows[0]["name"]), self._path(file_id)

    # ---------------------------------------------------------------- saved items
    def save(self, user: User, dataset_id: int, saved: bool) -> None:
        """Add a visible dataset to the user's saved items, or remove it."""
        row = self._row(dataset_id)
        if not self._visible(user, row):
            raise NotFoundError
        if saved:
            self._x("INSERT OR IGNORE INTO saved_datasets (user_id, dataset_id, saved) "
                    "VALUES (?, ?, ?)", (user.id, dataset_id, _now()))  # fmt: skip
        else:
            self._x("DELETE FROM saved_datasets WHERE user_id = ? AND dataset_id = ?",
                    (user.id, dataset_id))  # fmt: skip

    def saved(self, user: User) -> list[dict[str, Any]]:
        """The user's saved datasets, newest first, leaving out any no longer visible."""
        rows = self._q(
            "SELECT d.* FROM saved_datasets s JOIN datasets d ON d.id = s.dataset_id "
            "WHERE s.user_id = ? ORDER BY s.saved DESC",
            (user.id,),
        )
        return [self._summary(user, r) for r in rows if self._visible(user, r)]

    # ---------------------------------------------------------------- access requests
    def request_access(self, user: User, dataset_id: int, reason: str) -> int:
        """Ask for access to another institute's published request-only dataset.

        Returns the new request's id. Refused when the user already has a pending or approved
        request for it.
        """
        if not user.can("request_access"):
            raise AccountError("your role cannot request access")
        row = self._row(dataset_id)
        if row["status"] != "published":
            raise NotFoundError
        if row["institute_id"] == user.institute_id or row["access"] == "open":
            raise AccountError("this dataset does not need an access request")
        reason = clean_text(reason, "reason", 10, MAX_REASON)
        with self.store._transaction() as db:  # check and insert together (review P005-L3)
            open_one = db.execute(
                "SELECT 1 FROM access_requests WHERE dataset_id = ? AND user_id = ? "
                "AND status IN ('pending', 'approved')",
                (dataset_id, user.id),
            ).fetchone()
            if open_one:
                raise AccountError("you already have a pending or approved request")
            cur = db.execute(
                "INSERT INTO access_requests (dataset_id, user_id, reason, status, created) "
                "VALUES (?, ?, ?, 'pending', ?)",
                (dataset_id, user.id, reason, _now()),
            )
            return int(cur.lastrowid or 0)

    def withdraw(self, user: User, request_id: int) -> None:
        """Withdraw one of the user's own pending requests."""
        rows = self._q("SELECT status FROM access_requests WHERE id = ? AND user_id = ?",
                       (request_id, user.id))  # fmt: skip
        if not rows:
            raise NotFoundError
        if rows[0]["status"] != "pending":
            raise AccountError("only a pending request can be withdrawn")
        self._x("UPDATE access_requests SET status = 'withdrawn', decided = ? WHERE id = ?",
                (_now(), request_id))  # fmt: skip

    def decide(self, user: User, request_id: int, approve: bool) -> None:
        """Approve or reject a pending request for one of the decider's institute's datasets."""
        if not user.can("decide_requests"):
            raise NotFoundError
        rows = self._q(
            "SELECT r.status FROM access_requests r JOIN datasets d ON d.id = r.dataset_id "
            "WHERE r.id = ? AND d.institute_id = ?",
            (request_id, user.institute_id),
        )
        if not rows:
            raise NotFoundError
        if rows[0]["status"] != "pending":
            raise AccountError("this request has already been decided")
        status = "approved" if approve else "rejected"
        self._x(
            "UPDATE access_requests SET status = ?, decided = ?, decided_by = ? WHERE id = ?",
            (status, _now(), user.id, request_id),
        )
        self.store.admin_event(user, f"request_{status}", request_id)

    def _requests(self, where: str, args: tuple[Any, ...]) -> list[dict[str, Any]]:
        rows = self._q(
            "SELECT r.id, r.reason, r.status, r.created, r.decided, r.dataset_id, "
            "d.title AS dataset, i.name AS institute, u.username AS requester, "
            "ri.name AS requester_institute FROM access_requests r "
            "JOIN datasets d ON d.id = r.dataset_id JOIN institutes i ON i.id = d.institute_id "
            "JOIN users u ON u.id = r.user_id JOIN institutes ri ON ri.id = u.institute_id "
            f"WHERE {where} ORDER BY r.id DESC LIMIT 200",
            args,
        )
        return [dict(r) for r in rows]

    def my_requests(self, user: User) -> list[dict[str, Any]]:
        """The user's own requests, newest first (at most 200)."""
        return self._requests("r.user_id = ?", (user.id,))

    def incoming(self, user: User, status: str = "") -> list[dict[str, Any]]:
        """Requests for the institute's datasets, optionally of one ``status``; withdrawn
        ones are left out unless asked for (at most 200)."""
        if not user.can("decide_requests"):
            raise NotFoundError
        if status:
            return self._requests("d.institute_id = ? AND r.status = ?",
                                  (user.institute_id, status))  # fmt: skip
        return self._requests("d.institute_id = ? AND r.status != 'withdrawn'",
                              (user.institute_id,))  # fmt: skip

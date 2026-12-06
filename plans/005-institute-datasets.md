# Plan 005 — institute datasets: upload, file library, saved items, access requests

- Status: DONE 2026-12-06 (see CHANGELOG). Owner decision 2026-12-06: build the features from the reference board (IDEAS O3), **synthetic data only**: every upload is declared synthetic by an owner or admin, and the app keeps saying "do not upload real patient data".
- Server app only. The static Space has no accounts, so these pages do not exist there.

## What changes for the security story

Until now PrivyMed stored no document text at all. From this plan on:

- **The redaction tool still stores nothing.** Text sent to `/api/redact` is processed in memory, as before.
- **The dataset library stores the files institutes upload**, on the server's disk (`PRIVYMED_FILES`, default `files/` next to the database, git-ignored). They are meant to be synthetic, but the app cannot verify that, so the declaration is recorded (who and when) and the Security page says so.
- File contents and file names are never logged; logs carry ids, counts and sizes. Paths in URLs carry ids only (the access log records paths).

## Model

| Table | Holds |
|---|---|
| `datasets` | institute, title, summary, specialty, access (`open` or `request`), status (`draft` or `published`), who declared it synthetic and when |
| `dataset_files` | dataset, name, kind (`txt`, `csv`, `jsonl`, `json`), size, SHA-256, uploaded by and when; the bytes are on disk under the file id |
| `saved_datasets` | user, dataset |
| `access_requests` | dataset, requester, reason, status (`pending`, `approved`, `rejected`, `withdrawn`), who decided and when |

## Rules

- **Who:** owners and admins manage datasets and files and decide requests (`manage_datasets`, `decide_requests`). Owners, admins, reviewers and researchers can request access (`request_access`). Every signed-in role can browse and save.
- **Visibility:** published datasets are visible to every signed-in user of every institute. Drafts only to their own institute's managers.
- **Download:** members of the owning institute always; others when access is `open`, or after an approved request.
- **Publishing** needs at least one file and the synthetic declaration.
- **Files:** `.txt`, `.csv`, `.jsonl`, `.json`; UTF-8, no NUL bytes, parsed for their format; at most 2 MB each, 50 per dataset, 200 MB per institute. No archives (zip bombs). Downloads are attachments (`application/octet-stream`, `nosniff`), never rendered.
- **Upload transport:** the raw file body (no multipart dependency); the file name travels in the query string, which is never logged.
- **Admin log:** dataset created / published / unpublished / deleted, files uploaded / deleted, requests approved / rejected (ids only).

## UI (workspace)

- **Explore datasets:** search, filters (specialty, institute, format, access) with clear-all and active chips, result count, sort, pages.
- **Dataset detail:** tabs Overview, Files, Access, Institute; Save, Request access or Download; manage actions for the owning institute.
- **Saved:** the user's saved datasets.
- **Requests:** my requests (withdraw); for managers, incoming requests (approve / reject).
- **Upload:** wizard (Details → Files → Access → Review and publish with the declaration).
- **File library:** the institute's files: search, kind and dataset filters, bulk delete with confirmation, pages; and the institute's datasets.
- **Overview:** managers see pending requests.

## Tests

- pytest: permissions per role, visibility, download rules, validation (type, size, encoding, quota), publish needs files and declaration, no file names or contents in logs, CSRF.
- vitest: none new unless logic moves to the client.
- Screenshots at 1440 / 834 / 390 px of every new page, seeded by actually uploading synthetic files from the generated train split; axe scan extended to the new routes.

## Not in scope

- Notifications or email, analytics charts, invitations, previews of file contents, archives, virus scanning, real-data handling of any kind.

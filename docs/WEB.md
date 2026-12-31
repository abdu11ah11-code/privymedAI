# Web application (Milestone 10)

A FastAPI backend and a React frontend, served together by one process.

## Run locally

For a fresh clone, follow the [published model setup](../README.md#run-the-web-app-without-training-a-model). The commands below are for exporting the older RoBERTa model from an existing local checkpoint.

```powershell
uv run privymed-onnx-export          # once: builds models/onnx/roberta_s7 (needs the trained checkpoint)
cd web; npm ci; npm run build; cd .. # once: builds web/dist
uv run privymed-serve                # http://127.0.0.1:8000
```

- **Frontend development:** run `cd web; npm run dev`. The Vite dev server proxies `/api` to port 8000.
- **Environment variables:**

| Variable | Default | Meaning |
|---|---|---|
| `PRIVYMED_HOST` / `PRIVYMED_PORT` | 127.0.0.1 / 8000 | Bind address |
| `PRIVYMED_THREADS` | ONNX Runtime default | Intra-op threads per detection |
| `PRIVYMED_MAX_CONCURRENT` | 2 | Detections running at once; others wait |
| `PRIVYMED_QUEUE_TIMEOUT` | 20 | Seconds to wait for a slot before returning 503 |
| `PRIVYMED_WARMUP` | 1 | Load and warm the model at start-up |

## API

| Endpoint | Purpose |
|---|---|
| `GET /api/health` | Liveness, and which systems are available or loaded |
| `GET /api/systems` | Systems (with their dev results), redaction modes, text limit, disclaimer |
| `GET /api/examples` | Hand-written synthetic example notes (not from the benchmark) |
| `POST /api/redact` | `{text, system: hybrid\|hybrid_v1\|onnx\|regex, mode: mask\|label\|surrogate, indexed}` returns spans, redacted text, replacement offsets, counts and timings |
| `GET /api/datasets/available` | Ids of the open datasets this server can serve: train and dev, when the file is present and matches its manifest hash (plan 003). Empty for anonymous callers when login is required |
| `GET /api/datasets/{id}/download` | The JSONL file of an open dataset (`v1-train`, `v1-dev`); 404 for sealed, unknown, missing or changed files, 401 without a session when login is required |
| `GET /api/openapi.json` | API schema (the Swagger UI is disabled because it loads third-party scripts) |

- **Offsets** are Python code points into the submitted text. The UI converts them to UTF-16 before slicing (`web/src/offsets.ts`, tested with astral characters).
- **Systems:**
  - `hybrid` (default) uses OpenMed PII Small with rules (v2.0, 19 types). If that model is unavailable and `hybrid_v1` is available, the server falls back to `hybrid_v1`.
  - `hybrid_v1` uses RoBERTa with rules (v1.2, 9 types).
  - `onnx` uses RoBERTa without rules. The server shares an ONNX session when two systems use the same export.
  - `regex` is the rule baseline.
  - No system needs PyTorch at run time.

## Review and correction (plan 004)

- **In the tool:** after Redact, the Detected and Redacted panels sit side by side (stacked below 900 px). Click a highlight (or Enter/Space on it) to remove a false positive; click again to restore. Select missed text and pick a type to add it; spaces are trimmed, and a selection over 200 characters, across a line break or overlapping a kept highlight is refused. **Apply corrections** redacts again with exactly the reviewed spans; until then the Redacted panel is marked out of date and Copy/Download are disabled.
- **API:** `POST /api/redact` accepts `spans: [{start, end, label}]` (code points, at most 1,000). Detection is skipped, the spans are checked like predictions (known type, inside the text, start < end; overlaps are merged by the redactor) and a bad span gets a 422 that echoes nothing. The response has `reviewed: true`. The body limit grows by 64 bytes per allowed span.
- **Signed in:** the institute policy still decides mode and numbering, and the server drops reviewed spans of excluded types. Each applied correction is one audited redaction (counts only) marked **reviewed**, so the audit shows when detection was skipped; nothing else about the corrections is stored. If the server drops or merges reviewed spans, the tool reloads them and says so.
- **Static build:** reviewed spans skip the in-browser model.
- Overlapping detections are merged before review (as the redactor merges them), and adding over a removed highlight replaces it, so no highlight can hide another.
- **Keyboard:** highlights are buttons (Enter/Space removes or restores). To add without a mouse, type the missed text under the Detected panel and pick a type; every exact occurrence that overlaps no kept highlight is added.
- **NOT VERIFIED:** screen readers, touch selection on a real phone (checked in headless Edge with a programmatic selection).

## Accessibility and layout checks (redesign Phase 7)

- `node web/scripts/a11y.mjs <baseUrl> <passwordFile> <out.json>` runs axe-core 4.14.1 (WCAG 2.0/2.1 A and AA, WCAG 2.2 AA rules) and a horizontal-overflow check at 1440, 834 and 390 px, in light and dark mode, on: every public page (including the demo with a result open, a dataset and a family detail page, the legal pages, the application status page and the 404 page); every workspace page as owner (including Process with a result open); and the overview for the other four roles. It checks each sign-in and that each page rendered, counts any failure as an error (exit code 1), and never counts a failed scan as clean. Signed-in pages need the five `demo_*` accounts in a throwaway `PRIVYMED_DB`. Not scanned: the first-login password change screen.
- 2026-12-11, release 1.2.4 (`reports/ui/a11y_server_1.2.4.json`): 234 views, 222 scanned with **0 violations, 0 overflow**. The other 12 (researcher and owner opening the first dataset) could not run, because the throwaway test database had no datasets; those pages did not change in 1.2.4.
- 2026-12-06, plan 005 (`reports/ui/a11y_server.json`): with the dataset-library pages added (owner: explore, a dataset detail, saved, requests, upload, file library and its datasets tab; researcher: a dataset detail, saved, requests), 234 scans, **0 errors, 0 violations, 0 overflow**.
- 2026-12-06, server build: 174 scans, **0 errors, 0 violations, 0 overflow**, after three fixes: links inside running text underlined (`link-in-text-block`, 3 pages), scrollable example documents made focusable (`scrollable-region-focusable`), and a heading on the 404 page.
- An automated scan finds only part of the problems. **NOT VERIFIED:** a screen reader, real phones and tablets, Firefox and Safari, 200% zoom.

## Copy, selection and download check (release 1.2.1)

- `node web/scripts/copy_check.mjs <baseUrl> <out.json>` redacts the first example on `/demo` in headless Edge and reads the real clipboard after:
  - a manual selection of each pane;
  - Copy with the Clipboard API blocked (as in Hugging Face's iframe);
  - Copy with both copy methods blocked;
  - Download.

  It also hashes the labels screen readers announce. It writes pass/fail results and counts only.
- 2026-12-09:
  - On 1.2.0, 4 of 7 checks fail; on 1.2.1, all 7 pass (`reports/ui/copy_check_1.2.0.json`, `copy_check_1.2.1.json`).
  - The announced labels are identical in both.
  - The axe scan of the 90 public-page views is clean (0 violations, 0 overflow).
- **NOT VERIFIED:** the real Hugging Face iframe, Firefox, Safari, and the static build (it shares the same component).

## Public Space check (release 1.2.2)

- `node web/scripts/space_check.mjs <spaceUrl> <release>` runs after every Space deploy, in a fresh headless Edge profile. It checks:
  - on the live landing page, that every image decodes, that there is no Content Security Policy violation, and that the footer shows the release;
  - on the demo, after redacting `tests/fixtures/owner_test_note_2026-12-06.txt` with the in-browser model, what Copy gives: the first line is `[HOSPITAL_1], [ADDRESS_1]`, the email line is `Email: [EMAIL_1]`, and there are no `[TYPE:` labels.

  It reads the real clipboard when allowed. Otherwise it reads the fallback box, which shows exactly the text Copy would copy.
- On 1.2.1 it fails: both screenshots are blocked by `img-src`, because the Space redirects binary files to `us.aws.cdn.hf.co`.

## Screenshots for UI reviews (release 1.2.4)

- `node web/scripts/screenshots.mjs <baseUrl> <passwordFile> <outDir>` takes full-page PNG screenshots of the main pages: home, sign-in, Overview, Process document with a redacted example, My activity, Audit log, Users & roles and Settings. It covers desktop (1440 x 900), tablet (834 x 1112) and phone (390 x 844), in light and dark mode. `SIZES=desktop,mobile` and `SCHEMES=light` limit the run.
- It signs in as `demo_owner`, so run it against a server with a throwaway `PRIVYMED_DB` and the demo accounts, never the real database. Redacting the example note adds a counts-only audit row to that database.
- It prints file names only, never page text. Pair it with `web/scripts/a11y.mjs` for the accessibility and overflow scan.
- Edge may autofill the sign-in fields from the Windows profile even in a fresh headless profile; the app itself never pre-fills them.

## Synthetic dataset catalog (plan 003, Part B)

`#/datasets` on the public site and `#/workspace/datasets` in the workspace list PrivyMed's own generated corpora.

- **Where the numbers come from.** `uv run privymed-catalog build` reads the frozen manifests in `data/manifests` and the train and dev files, and writes `web/src/static/catalog.json`. The pages only display that file, and a test fails if `Datasets.tsx` contains a hard-coded number. Another test rebuilds the catalog from the data and compares it with the committed file. That test is skipped where the git-ignored data is absent.
- **Sealed splits.**
  - Test-ID shows only the document, span and family totals and the SHA-256 recorded in its manifest.
  - The test-OOD drafts show only their hash, marked "In review".
  - Neither file is opened (tested with a spy on `Path.open`), their family names are not copied, and neither can be downloaded, even when the file is present and intact (tested).
- **Open splits.** Train and dev show:
  - per-type span counts;
  - noise levels and multi-document bundles;
  - every template family, with one example document each;
  - provenance: the generator commit, Faker and Python versions, the seed and the regeneration command.

  The example documents are synthetic, and dev examples are visible to developers anyway (rule 3 restricts only the test sets).
- **Downloads.** Downloads are served only for train and dev, and only while the file still matches its manifest hash. A request names an id, never a path. Deployments without the generated data (the Docker image, the static Space, an installed package without the repository) offer the regeneration command instead; with the Faker and Python versions shown under Provenance the file should be byte-identical. The download routes are public on the demo, but with `PRIVYMED_REQUIRE_LOGIN=1` they need a signed-in account, as `/api/redact` does. The catalog pages stay public, since they show only synthetic metadata.
- **What counts as open.** A split is open only if all of the following hold:
  - its manifest version is a frozen release (`v` followed by digits);
  - its name is `train` or `dev`;
  - its file is `<split>.jsonl` inside `data/`;
  - that file is not also listed by a sealed entry.

  Everything else is sealed or in review. Malformed manifests disable downloads; they do not cause a server error.
- **Committed examples.** `catalog.json` deliberately includes one generated train or dev document per family, an exception to "no generated datasets in git". They are synthetic, there are 24 of them, and they let the static Space show an example without data files.

## Institute datasets (plan 005)

Server app only (the static Space has no accounts). Institutes publish **synthetic** datasets; researchers at other institutes on the same server find, save and request them. Plan: [`plans/005-institute-datasets.md`](../plans/005-institute-datasets.md).

- **Pages:** Explore datasets (search, filters, sort, pages), dataset detail (Overview, Files, Access, Institute tabs), Saved, Access requests (sent and, for owners/admins, incoming), Upload dataset (Details → Files → Access → Review), File library (files with bulk delete, and the institute's datasets). The Overview shows owners and admins pending requests.
- **API:** `/api/library/...`, listed in `src/privymed/api/library_routes.py`. Anything a user may not see answers 404.
- **Who:** owners and admins manage datasets and files and decide requests; owners, admins, reviewers and researchers can request access; every signed-in role can browse and save. Drafts are visible only to their own institute's owners and admins.
- **Downloads:** members of the owning institute always; others when access is open, or after an approved request. Files are sent as attachments (`application/octet-stream`), never rendered.
- **Files:** `.txt`, `.csv`, `.jsonl`, `.json`; UTF-8 without NUL bytes, parsed for their format; at most 2 MB (2,000,000 bytes) each, 50 per dataset, 200 MB per institute; no archives. The upload is the raw request body (only that path accepts more than the redaction body limit), handled off the event loop; the file name travels percent-encoded in the `X-File-Name` header, never in a URL, so access logs of PrivyMed or of a proxy in front of it do not record it.
- **Storage:** this is the one part of PrivyMed that stores text. Files are written to `PRIVYMED_FILES` (default `files/` next to the database, git-ignored under `data/`) under their numeric id; deleting a file or dataset removes them (a file still open on Windows is left and its id logged as a warning). File names and contents are never logged.
- **Turning uploads off:** `PRIVYMED_UPLOADS` set to `0`, `false`, `off` or `no` (any case). Off in hospital deployments (owner decision 2026-12-06; the Dockerfile sets `0`); on by default for the demo, where the library holds synthetic data only. Creating a dataset or uploading a file then answers 403, `/api/me` reports `uploads: false`, and the UI hides Upload dataset and Add files. Existing datasets and files can still be browsed, downloaded and deleted (`test_uploads_can_be_turned_off`).
- **Synthetic only:** publishing needs the publisher to declare that every file is synthetic; the declaration (who, when) is stored and shown. Adding a file to a published dataset returns it to draft, so new files are never downloadable before a new declaration. PrivyMed cannot verify the claim.
- **Seen across institutes:** for a published dataset, any signed-in user sees its title, summary, institute, file names, sizes and SHA-256 hashes, and the publisher's username; only downloads are gated. An approval covers files added later and cannot be revoked (unpublish or delete the dataset instead). The incoming-request list shows the latest 200.
- **Admin log:** dataset created, updated, published, unpublished and deleted; file uploaded and deleted; request approved and rejected (ids only).
- **Checked:** `tests/test_plan005.py` (permissions per role, visibility, publish rules, file validation and limits, cross-institute isolation, download rules, the request flow, saved items, no names or contents in server logs). The wizard was driven end to end in headless Edge with synthetic train-split files, and the new pages were captured at 1440, 834 and 390 px (screenshots not committed). The axe scan (`web/scripts/a11y.mjs`) covers the new pages; its output is `reports/ui/a11y_server.json`. NOT VERIFIED: a screen reader, real devices, Firefox and Safari, many concurrent uploads, and very large libraries.

## Privacy and robustness design

- **Exception firewall.** `PrivacyGuard`, a pure ASGI middleware, wraps the application. Every exception is caught, only its class name is logged, and the client gets a generic 500. Without it, uvicorn logs full tracebacks, whose messages can contain request text; the independent review reproduced exactly that. A test runs a real uvicorn server in-process and checks every log record, and it fails if the guard is removed.
- **No text in logs or errors.**
  - The access log is written by the guard: method, path without query string, status and duration (uvicorn's own access log is off).
  - The per-request log line has counts only.
  - Validation errors return location, type and message only; FastAPI's default handler would echo the input. Lone surrogates are rejected with 422 before processing.
- **Size limits:**
  - 10,000 characters per text;
  - a `Content-Length` check;
  - a byte counter on the incoming body, so chunked uploads cannot bypass the limit (413).
- **Bounded CPU:** at most `PRIVYMED_MAX_CONCURRENT` detections run at once. Others wait up to `PRIVYMED_QUEUE_TIMEOUT` seconds, then get a 503.
- **Headers on every response, errors included:** CSP `default-src 'self'` with no inline script or style, `base-uri 'none'`, `object-src 'none'`, and embedding allowed only from Hugging Face; `nosniff`; `no-referrer`; and `Cache-Control: no-store` on the API.
- **Storage:**
  - redaction stores no text (the dataset library above is the only part that stores files);
  - anonymous use sets no cookies and stores nothing;
  - signed-in users get one HttpOnly session cookie and nothing else (no tracking);
  - the page uses no browser storage and makes no third-party requests.

## Institute accounts (plans 001 and 002)

Optional sign-in for institutes, in the server app only. The free static demo has no server, so it has no accounts.

- **Roles (plan 002).** The API checks permissions from one table (`accounts.PERMISSIONS`), never role names. `/api/me` sends the caller's permissions, so the UI does not duplicate the table.

  | Permission | Owner | Admin | Reviewer | Researcher | Viewer |
  |---|:-:|:-:|:-:|:-:|:-:|
  | Process documents under the policy | ✓ | ✓ | ✓ | ✓ | |
  | Institute totals (counts only) | ✓ | ✓ | ✓ | | ✓ |
  | Audit and admin log | ✓ | ✓ | ✓ | | |
  | Manage reviewer, researcher and viewer accounts | ✓ | ✓ | | | |
  | Set the redaction policy | ✓ | ✓ | | | |
  | Manage administrators | ✓ | | | | |

  - Nobody can create or delete an owner through the API.
  - Nobody can delete their own account.
  - Anonymous use of the demo is unchanged.
  - Databases from plan 001 are migrated on start-up: `user` becomes `researcher` and `admin` stays `admin`. Sessions and audit rows survive (tested).
- **Sign-in** accepts a username or an email address (optional, unique, lower-cased).
- **First-login password change.** Every account whose password someone else chose has to choose its own before anything else: accounts made by an admin, the owner of an approved application, and `privymed-admin create-user --temporary`. Until then, every endpoint except `/api/me`, `/api/auth/password` and `/api/auth/logout` answers 403. Changing a password ends every session of the account and issues a fresh one.
- **Institutional applications.** `#/apply` is a 6-step form:
  1. institution;
  2. contact;
  3. intended use;
  4. data declaration;
  5. owner username;
  6. review and declarations.

  How it is handled:
  - The server validates the whole application again. Unknown fields are refused, and it never echoes input in errors.
  - Applications are limited to 5 per address per hour.
  - The applicant gets a reference and a **status token, shown once** and stored only as SHA-256. `#/apply/status` uses both.
  - The deployment's operator decides with `privymed-admin applications list | show | approve | reject | delete`. Approving creates the institute and its owner with a temporary password, printed once for the operator to deliver out of band.
  - Email notifications are **not implemented**.
- **Policy:** for a signed-in user, the institute's policy overrides whatever the request asks for. Types that are switched off are left in the text. **PATIENT and STAFF can never be switched off** (owner decision).
- **Enforcement scope:** with `PRIVYMED_REQUIRE_LOGIN=1` (required for institute deployments), anonymous redaction is refused. Without it (the public demo), the policy governs only signed-in requests. An expired or invalid session always gets 401, never a silent anonymous result; responses say `policy_applied`.
- **Audit:** every signed-in redaction records who, when, system, mode, the number of characters and the entity counts. No database column can hold document text. A test searches the raw database bytes for submitted text and passwords.
- **Security:**
  - Argon2id password hashes;
  - 256-bit session tokens, stored only as SHA-256 and valid for 8 hours;
  - an HttpOnly, SameSite=Strict cookie scoped to `/api`, made `Secure` with `PRIVYMED_SECURE_COOKIES=1` behind HTTPS;
  - a per-session CSRF token on every state-changing request;
  - failed sign-ins limited per account (username and email share one budget) and address (5 in 15 minutes), per address (30), and per account from any address, with a back-off of 30 s doubling to 15 min after 10 failures in an hour; refusals are 429 with `Retry-After`, and unknown usernames behave exactly like known ones;
  - strict isolation between institutes (an admin can't see or change another institute's users, policy or audit);
  - Argon2id at 19 MiB, t=2, p=1, at most 2 verifications at once, and a 60-minute idle timeout;
  - admin actions recorded with fixed action names.
- **Threat model and accepted risks:** [`THREAT_MODEL.md`](THREAT_MODEL.md). Behind a reverse proxy, set `PRIVYMED_FORWARDED_ALLOW_IPS` so sign-in limits use the real client address.
- **Accounts:** there is no open sign-up. Accounts come from an approved application, an institute admin, or the operator:
  ```powershell
  uv run privymed-admin create-institute "Margalla Teaching Hospital"
  uv run privymed-admin create-user --institute "Margalla Teaching Hospital" --username sana --role owner --email sana@example.org --temporary
  ```
  The password is read from a hidden prompt, never from a command-line argument.
- **Forgotten passwords:** `uv run privymed-admin reset-password --username sana` (owners included) prints a temporary password once. The account must change it at its next sign-in, its sessions end, its sign-in failures stop counting, and the admin log records the reset by user id.
- **HTTPS:** set `PRIVYMED_SECURE_COOKIES=1` whenever the app is served over HTTPS. It is off by default for local development, and the server warns at start-up when it listens on a non-loopback address without it. The database is `PRIVYMED_DB` (default `data/app/privymed.db`, git-ignored).

## Not implemented / not verified

- Not implemented: email delivery (application decisions, password reset), a web console for the operator, automatic expiry of applications (delete them with the CLI), single sign-on, multi-factor authentication or account lock-out beyond the sign-in rate limit, and per-client rate limiting of redaction (concurrency is bounded globally).
- Accessibility follows WAI-ARIA patterns (labelled controls, radio and tab groups with arrow keys, screen-reader text for entity types). It has not been checked with an audit tool or a screen reader.
- Visual check (plan 003, 2026-12-01): every workspace screen, sign-in, apply, demo and home were captured in headless Microsoft Edge at 1440, 834 and 390 px wide, in light mode (dark mode for the key workspace screens), with the five demo roles and real redactions of the shipped synthetic examples. The mobile drawer's focus and Escape behaviour was scripted and checked in the same browser. NOT VERIFIED: Firefox and Safari, an axe scan, a screen reader, and a human review of the screens.
- Not a certified de-identification tool, and no compliance claim is made.

# Web application (Milestone 10)

A FastAPI backend and a React frontend, served together by one process.

## Run locally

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
| `POST /api/redact` | `{text, system: hybrid\|onnx\|regex, mode: mask\|label\|surrogate, indexed}` returns spans, redacted text, replacement offsets, counts and timings |
| `GET /api/openapi.json` | API schema (the Swagger UI is disabled because it loads third-party scripts) |

- **Offsets** are Python code points into the submitted text. The UI converts them to UTF-16 before slicing (`web/src/offsets.ts`, tested with astral characters).
- **Systems:**
  - `hybrid` (default) is RoBERTa plus rules A/B/C on an ONNX fp32 backbone. Its dev predictions are identical to the PyTorch hybrid on all 600 documents (E-010).
  - `onnx` is RoBERTa without rules. It shares the hybrid's ONNX session, so one model is in memory.
  - `regex` is the rule baseline.
  - No system needs PyTorch at run time.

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
  - 5 failed sign-ins per username and address within 15 minutes, then a block;
  - strict isolation between institutes (an admin can't see or change another institute's users, policy or audit);
  - Argon2id at 19 MiB, t=2, p=1, at most 2 verifications at once, and a 60-minute idle timeout;
  - admin actions recorded with fixed action names.
- **Threat model and accepted risks:** [`THREAT_MODEL.md`](THREAT_MODEL.md). Behind a reverse proxy, set `PRIVYMED_FORWARDED_ALLOW_IPS` so sign-in limits use the real client address.
- **Accounts:** there is no open sign-up. Accounts come from an approved application, an institute admin, or the operator:
  ```powershell
  uv run privymed-admin create-institute "Margalla Teaching Hospital"
  uv run privymed-admin create-user --institute "Margalla Teaching Hospital" --username sana --role owner --email sana@example.org --temporary
  ```
  The password is read from a hidden prompt, never from a command-line argument. The database is `PRIVYMED_DB` (default `data/app/privymed.db`, git-ignored).

## Not implemented / not verified

- Not implemented: email delivery (application decisions, password reset), a web console for the operator, automatic expiry of applications (delete them with the CLI), single sign-on, multi-factor authentication or account lock-out beyond the sign-in rate limit, and per-client rate limiting of redaction (concurrency is bounded globally).
- Accessibility follows WAI-ARIA patterns (labelled controls, radio and tab groups with arrow keys, screen-reader text for entity types). It has not been checked with an audit tool or a screen reader.
- Visual check (plan 003, 2026-12-01): every workspace screen, sign-in, apply, demo and home were captured in headless Microsoft Edge at 1440, 834 and 390 px wide, in light mode (dark mode for the key workspace screens), with the five demo roles and real redactions of the shipped synthetic examples. The mobile drawer's focus and Escape behaviour was scripted and checked in the same browser. NOT VERIFIED: Firefox and Safari, an axe scan, a screen reader, and a human review of the screens.
- Not a certified de-identification tool, and no compliance claim is made.

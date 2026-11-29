# 001 — Institute accounts with redaction policies

- Status: DONE (2026-11-30, built at the owner's request before M8/M12). Independent security review: 0 critical, 4 important, 9 minor, all fixed or documented as accepted risks (`docs/THREAT_MODEL.md`)
- Decision: PATIENT and STAFF are always redacted (the owner's open question; the recommended default was taken)
- Scope note: server app only, since the free static Space has no server for accounts
- Idea from: owner, 2026-11-29 (O1 in `IDEAS.md`; Option A chosen)

## What

Two kinds of accounts, scoped to an **institute**:

- **Institute admin:**
  - sets the institute's redaction policy: which entity types to redact (any of the 9), the mode (mask / label / surrogate, numbering), and the system (hybrid / RoBERTa / regex);
  - manages the institute's users;
  - views the audit log.
- **User:**
  - redacts text or `.txt` files under the institute's policy, without being able to change it;
  - sees their own recent activity (counts only).

**Documents are never stored.** Only an audit record of counts is kept: who, when, system, mode, number of characters, and entities per type. The anonymous demo page keeps working as it does now.

## Why

- **It's realistic:** hospitals decide centrally what must be removed; staff shouldn't have to choose.
- **It shows portfolio-relevant engineering:** authentication, role-based access control, multi-tenant data isolation, and audit logging.
- **It stays inside the project rules:** synthetic data only, no stored text, no compliance claims.

## How we'll know it worked (acceptance tests)

1. **Roles are enforced.** A user cannot read or change the policy. An admin of institute X cannot see or change anything of institute Y, whether users, policy or audit. Each case is an API test.
2. **The policy is applied.**
   - An entity type that is switched off stays in the output unchanged.
   - Mode and system follow the policy, whatever the request says.
   - Tested per setting.
3. **No text at rest.** After a test session, the database file and all logs contain none of the submitted text or detected values; a byte search for known synthetic secrets must find nothing.
4. **Sessions are sound:**
   - passwords are hashed with Argon2;
   - the session cookie is `HttpOnly`, `Secure` (in deployment) and `SameSite=Strict`;
   - state-changing requests are protected against CSRF;
   - sessions expire;
   - logins are rate-limited.
   - Each is a test.
5. **The anonymous demo is unchanged:** all current M10 API tests still pass.
6. **Independent review** with no open critical or important findings.

## Approach (steps)

1. **Data model** (SQLite with the standard-library `sqlite3` module and parameterised queries; SQLAlchemy was planned but turned out to be unnecessary):
   - `institutes`;
   - `users` (role admin/user, `institute_id`, Argon2 hash);
   - `policies` (one per institute);
   - `audit_events` (counts only; no text column exists by design).
2. **Auth:**
   - `POST /api/auth/login|logout` and `GET /api/me`;
   - server-side sessions with a random token in an HttpOnly cookie;
   - a CSRF token header on state-changing requests;
   - login rate limiting.
3. **Admin API:**
   - `GET|PUT /api/institute/policy`;
   - `GET|POST|DELETE /api/institute/users`;
   - `GET /api/institute/audit`.
4. **Policy-aware redaction:** `POST /api/redact` applies the logged-in user's institute policy (filter spans by type, then redact) and writes an audit event.
5. **Seeding CLI:** `privymed-admin create-institute / create-user`. Passwords come from the prompt or the environment and are never committed. Demo accounts are created only in the demo deployment.
6. **Frontend:** login page; admin pages for the policy form, users and the audit table; the user page with the policy shown read-only.
7. **Documentation:** a threat model (what is protected, against whom, what isn't), `docs/WEB.md` updated, and a new ADR.

## Risks and what could go wrong

- **Auth bugs are security bugs.** Use well-known libraries (argon2-cffi, SQLAlchemy) rather than hand-rolled crypto. Isolation tests run for every endpoint, and the independent review focuses on authorisation.
- **Turning entity types off reduces privacy.** The UI and API must say clearly that disabled types are *not* redacted. Optionally, PATIENT and STAFF could be made impossible to switch off.
- **Cookies change the privacy story.** `docs/WEB.md` currently says "no cookies"; it must be updated honestly to "one session cookie, no tracking".
- **Scope creep** (password reset by email, SSO, file formats beyond `.txt`): explicitly out of scope for 001. Each could be a later plan.
- **Hosting:** a free Hugging Face Space has non-persistent disk by default, so accounts and the audit log would reset. Acceptable for a demo; to be stated in the README.

## Effort and what it needs from the owner

- **About 3–4 sessions:** backend and tests 1.5, frontend 1, review and fixes 1, docs 0.5.
- **From the owner:** a decision on whether PATIENT and STAFF may be switched off by admins, and a review of the UI.

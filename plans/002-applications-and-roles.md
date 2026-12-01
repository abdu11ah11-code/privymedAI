# Plan 002: Institutional applications, five roles, email sign-in, first-login password change

Redesign Phase 5 (owner approved "do everything" for the enterprise redesign brief). It builds on plan 001.

## Scope

1. **Five roles, enforced by the backend.** A single permission table in `accounts.py`; the API checks permissions, never role names. `/api/me` returns the caller's permissions so the frontend does not duplicate the table.

   | Permission | owner | admin | reviewer | researcher | viewer |
   |---|:-:|:-:|:-:|:-:|:-:|
   | `process` (redact under the policy) | ✓ | ✓ | ✓ | ✓ | |
   | `view_reports` (institute aggregates, counts only) | ✓ | ✓ | ✓ | | ✓ |
   | `view_audit` (per-event audit and admin log) | ✓ | ✓ | ✓ | | |
   | `manage_users` (reviewer/researcher/viewer accounts) | ✓ | ✓ | | | |
   | `manage_policy` | ✓ | ✓ | | | |
   | `manage_admins` (create/delete admin accounts) | ✓ | | | | |

   - Nobody can create or delete an owner through the API. The owner comes from an approved application or from `privymed-admin`.
   - Nobody can delete their own account.
   - An admin cannot delete another admin or the owner.
   - Legacy databases are migrated: role `user` becomes `researcher` and `admin` stays `admin`. The table is rebuilt, because SQLite cannot alter a CHECK constraint, with foreign keys switched off for the rebuild so no session or audit row is lost. A test covers the migration.

2. **Sign in with username or email.**
   - `users.email` is optional, unique and lower-cased.
   - An identifier containing `@` is looked up as an email.
   - The same timing-equalising dummy hash, rate limiter and generic error apply.
   - Emails are never logged.

3. **First-login password change.**
   - `users.must_change_password` is set for every account whose password someone else chose: accounts created by an admin, the owner created from an approved application, and `privymed-admin create-user --temporary`.
   - While the flag is set, every endpoint except `/me`, `/auth/logout` and `/auth/password` answers 403 `password change required`. This is enforced in the shared sign-in dependency and in `/api/redact`.
   - `POST /api/auth/password {current, new}`:
     - checks the current password, which is rate-limited like sign-in;
     - requires the new password to differ and to be 10–256 characters;
     - clears the flag;
     - **ends all of the user's sessions** and issues a fresh one.
   - Any signed-in user can change their password the same way.

4. **Institutional application, a 6-step wizard.**
   - The browser shows 6 steps:
     1. institution;
     2. contact;
     3. intended use;
     4. data declaration;
     5. requested owner account;
     6. review and declarations.
   - The server receives one validated payload at the end; the steps are presentation only.
   - `POST /api/applications` is public:
     - rate-limited per address (bounded table);
     - every field is length-bounded and typed (enums where possible);
     - it returns a **reference** (`APP-` + random code, not a sequential id) and a **status token** that is shown once and stored only as SHA-256.
   - `POST /api/applications/status {reference, token}` returns `submitted | approved | rejected` and nothing else.
   - **Operator approval** happens in `privymed-admin applications list | show | approve | reject | delete`. The operator runs the deployment, so there is no in-app platform-operator role.
     - Approve creates the institute and an **owner** account with a generated temporary password. The password is printed once to the operator, who delivers it out of band; `must_change_password` is set.
     - Delete removes an application's contact details.
   - Email notifications are **Planned** (labelled as such), because nothing sends email.
   - The static build has no server, so its `/apply` page says applications need a server deployment.

## Not in scope (labelled honestly)

- Email delivery.
- A web console for the operator.
- Automatic retention or expiry of applications (manual delete only).
- Password reset by email.

## Privacy

- Applications hold an institution contact's name, email and phone. That is not patient data, but it is personal data:
  - it is never logged;
  - it is shown only to the operator CLI;
  - it is deletable.
- The form asks applicants to **declare** they will use synthetic or approved test data only. Nothing is claimed about compliance.

## Acceptance tests

- Every permission cell above, as API tests: allowed gives 2xx, denied gives 403.
- A viewer's `/api/redact` gives 403.
- Admin vs owner: an admin cannot create or delete an admin; the owner can; nobody can create an owner through the API.
- Email sign-in works; wrong email and wrong password give the same 401; emails are absent from logs.
- The forced password change:
  - blocks the workspace endpoints and redact;
  - after a change, old sessions are invalid;
  - the new password works and the old one fails.
- Applications:
  - a valid one is stored;
  - invalid ones are refused without echoing input;
  - the rate limit holds;
  - status works only with the right token;
  - approve creates institute + owner with the forced change;
  - delete removes the row.
- A legacy database (admin/user CHECK) migrates with sessions and audit rows intact.
- Independent review by ECC reviewers (`security-reviewer`, `python-reviewer`, `react-reviewer`), with findings fixed and regression-tested.

## Status: DONE

- Implemented with the acceptance tests in `tests/test_plan002.py` (28 tests) and `web/src/apply.test.ts`; mutation-checked.
- Independent review by three ECC agents:
  - `security-reviewer`: 0 critical, 1 important, 4 minor;
  - `python-reviewer`: 0 critical, 2 important, 5 minor;
  - `react-reviewer`: 0 critical, 3 important, 7 minor.
- Every finding is fixed with a regression test, or recorded as an accepted risk in `docs/THREAT_MODEL.md`. Accepted:
  - username and email give separate sign-in budgets;
  - concurrent approvals are guarded but not tested concurrently;
  - migrated institutes need an owner created by the operator;
  - 32-bit application references (the 192-bit token protects the status);
  - no route-level permission guard in the UI (the server answers 403).
- NOT VERIFIED: the new screens in a real browser and with a screen reader.

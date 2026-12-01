# Threat model: institute accounts (plans 001 and 002)

Scope: the server app (`privymed.api`) with institute accounts. The static in-browser demo has no server and no accounts; text never leaves the visitor's browser there.

## What is protected

| Asset | Protection |
|---|---|
| Document text | Never stored or logged. It is processed in memory per request. Only counts reach the audit log, and no database column can hold text (tested on raw database bytes). |
| Passwords | Argon2id at explicit OWASP parameters (19 MiB, t=2, p=1). Never logged and never accepted as command-line arguments. |
| Sessions | 256-bit random tokens, stored only as SHA-256. 8 h absolute lifetime and 60 min idle timeout. Cookie: HttpOnly, SameSite=Strict, path `/api`, `Secure` when `PRIVYMED_SECURE_COOKIES=1` (set in the Dockerfile). |
| Institute policy | Applied server-side to every signed-in redaction, overriding the request. PATIENT and STAFF can't be switched off. |
| Tenant data | Every admin query is scoped to the admin's institute. Tests cover users, policy and audit. |
| Role boundaries (plan 002) | Permissions from one table (`accounts.PERMISSIONS`), checked server-side on every endpoint and on redaction. Owners are never created or deleted through the API; admins only by the owner. | `test_permission_matrix` (all 5 roles), `test_admin_cannot_manage_admins_or_owner`, `test_owner_manages_admins_but_never_owners` |
| Applicant contact data (plan 002) | Stored only in the `applications` table, never logged, shown only to the operator CLI, deletable (`privymed-admin applications delete`). The status token is stored as SHA-256. | `test_applications_never_logged`, `test_application_lifecycle` |

## Threats and mitigations

| Threat | Mitigation | Test |
|---|---|---|
| Password guessing | 5 failures per username+address and 30 per address in 15 min. Bounded limiter table (oldest entries evicted). | `test_wrong_password_and_rate_limit`, `test_per_address_limit_blocks_username_spraying`, `test_limiter_is_bounded_and_evicts` |
| Memory / CPU exhaustion through sign-in (review P001-I2) | Explicit Argon2 cost; at most `PRIVYMED_LOGIN_CONCURRENT` (2) verifications at once, otherwise 503; credentials of the wrong shape (bad username, password over 256 characters, invalid Unicode) rejected before hashing. | `test_sign_in_is_gated`, `test_oversized_or_invalid_password_is_cheap_and_safe` |
| Username enumeration by timing | Unknown or malformed usernames still run one hash verification. | Measured by the review (107 vs 111 ms median) |
| Cross-site request forgery | SameSite=Strict, plus a per-session CSRF token on every state-changing request, including redaction and logout. | `test_cookie_flags_csrf_and_logout`, `test_logout_needs_csrf_for_a_valid_session` |
| Stale session silently downgraded to anonymous (review P001-I1) | A present but invalid session cookie gets 401 on redaction, never an anonymous result. Responses carry `policy_applied`, and the UI refuses results without it while signed in. | `test_stale_session_is_refused_not_downgraded` (deleted, expired, idle, garbage); mutation-checked |
| Bypassing the policy by not signing in (review P001-I4) | `PRIVYMED_REQUIRE_LOGIN=1` refuses anonymous redaction. **Institute deployments must set it.** The public demo leaves it off, so there the policy only governs signed-in requests. | `test_require_login_refuses_anonymous_redaction` |
| Session fixation / leftover sessions | A new sign-in ends the browser's previous session. Deleting a user deletes their sessions (cascade). | `test_new_sign_in_ends_previous_session` |
| Text or secrets in logs | `PrivacyGuard` exception firewall (Milestone 10). Failed sign-ins log no username. Error messages never echo input. | `test_database_and_logs_never_hold_text`, `test_surrogate_password_on_add_user_is_not_echoed` |
| Temporary passwords left in use (plan 002) | Accounts whose password someone else chose must change it before any other endpoint answers; the change ends every session of the account and issues a fresh one. | `test_forced_password_change`, `test_password_change_ends_other_sessions` (mutation-checked) |
| Application spam (plan 002) | 5 submissions per address per hour (check and record under one lock); at most 500 pending applications in total, then 503; status look-ups: 30 failures per address per 15 min. | `test_application_rate_limit`, `test_pending_applications_are_capped`, `test_status_lookups_are_rate_limited` |
| Half-approved application (review P002-P1) | Institute, policy, owner and status change are one SQLite transaction. | `test_approval_is_atomic` |
| Failed schema migration (review P002-P2) | The users-table rebuild runs in one transaction with the foreign-key check before COMMIT; any error rolls back. | `test_failed_migration_rolls_back`, `test_legacy_database_migrates_without_losing_rows` |
| Admin misuse | Every policy change and user creation/deletion is recorded in `admin_events` (fixed action names, no free text) and shown to admins. | `test_admin_actions_are_logged_without_free_text` |

## Accepted risks (documented, not fixed)

- **Usernames and emails are global.** Creating an existing one returns a generic "username or email unavailable", which still reveals that it exists somewhere (review P001-M1). Mitigation: admin actions are logged. An admin could pre-register an email to block a pending application's approval; the operator then approves with `--username` (the email stays the applicant's), or contacts them.
- **Username and email are separate sign-in keys.** The per-account limit counts each identifier separately, so one account gets two budgets (10 instead of 5 attempts per address per 15 min). The per-address limit (30) still applies.
- **Concurrent decisions.** Approve and reject check `status = 'submitted'` inside the same statement, so two operators cannot both decide one application; this is not exercised by a concurrent test.
- **Migrated institutes have no owner.** Plan 001 databases keep their `admin`s; nobody can manage administrators there until the operator creates an owner (`privymed-admin create-user --role owner`).
- **Lock-out of a known username.** An attacker who knows a username can block its sign-in from the attacker's own address for 15 min. Behind a reverse proxy all clients share one address, unless `PRIVYMED_FORWARDED_ALLOW_IPS` is set to the proxy's address so the real client address is used.
- **One owner per institute, by convention.** The API cannot create or remove owners; self-deletion is blocked. If the only owner leaves, the operator creates a new one with `privymed-admin`.
- **Embedding.** The SameSite=Strict cookie is dropped when the app is embedded in another site's frame. Signing in then fails with an explicit message ("open the app directly"); it never falls back silently.
- **Proxy configuration.** Rate limits use the client address. `PRIVYMED_FORWARDED_ALLOW_IPS=*` would let any client spoof it through `X-Forwarded-For`; the server logs a warning at start-up if it is set (review P002-S3).
- **Not implemented:** password reset, email delivery, multi-factor authentication, single sign-on, an admin "revoke all sessions" action, and per-client rate limiting of redaction.
- **Hosting:** the SQLite database lives on the server's disk. On hosts without persistent storage, accounts and the audit log are lost on restart.
- **No compliance claim:** this is a research prototype for synthetic data.

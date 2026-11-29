# Threat model: institute accounts (plan 001)

Scope: the server app (`privymed.api`) with institute accounts. The static in-browser demo has no server and no accounts; text never leaves the visitor's browser there.

## What is protected

| Asset | Protection |
|---|---|
| Document text | Never stored or logged. It is processed in memory per request. Only counts reach the audit log, and no database column can hold text (tested on raw database bytes). |
| Passwords | Argon2id at explicit OWASP parameters (19 MiB, t=2, p=1). Never logged and never accepted as command-line arguments. |
| Sessions | 256-bit random tokens, stored only as SHA-256. 8 h absolute lifetime and 60 min idle timeout. Cookie: HttpOnly, SameSite=Strict, path `/api`, `Secure` when `PRIVYMED_SECURE_COOKIES=1` (set in the Dockerfile). |
| Institute policy | Applied server-side to every signed-in redaction, overriding the request. PATIENT and STAFF can't be switched off. |
| Tenant data | Every admin query is scoped to the admin's institute. Tests cover users, policy and audit. |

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
| Admin misuse | Every policy change and user creation/deletion is recorded in `admin_events` (fixed action names, no free text) and shown to admins. | `test_admin_actions_are_logged_without_free_text` |

## Accepted risks (documented, not fixed)

- **Usernames are global.** Creating an existing username returns a generic "username unavailable", which still reveals that the name exists somewhere (review P001-M1). Mitigation: admin actions are logged.
- **Lock-out of a known username.** An attacker who knows a username can block its sign-in from the attacker's own address for 15 min. Behind a reverse proxy all clients share one address, unless `PRIVYMED_FORWARDED_ALLOW_IPS` is set to the proxy's address so the real client address is used.
- **Admins are equal.** Any institute admin can create or delete other admins; self-deletion is blocked, so an institute keeps at least one admin.
- **Embedding.** The SameSite=Strict cookie is dropped when the app is embedded in another site's frame. Signing in then fails with an explicit message ("open the app directly"); it never falls back silently.
- **Not implemented:** password reset, password change, multi-factor authentication, single sign-on, an admin "revoke all sessions" action, and per-client rate limiting of redaction.
- **Hosting:** the SQLite database lives on the server's disk. On hosts without persistent storage, accounts and the audit log are lost on restart.
- **No compliance claim:** this is a research prototype for synthetic data.

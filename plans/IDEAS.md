# Ideas backlog

Add new ideas at the top of "Owner's ideas". Status: NEW · PLANNED · IN PROGRESS · DONE · LATER · DROPPED.

## Owner's ideas

| # | Idea | Status | Notes |
|---|---|---|---|
| O1 | Login for users and institutes: institutes upload their data, users get data | IN PROGRESS: Option A built (server app), review pending → [`001-institute-policies.md`](001-institute-policies.md) | 2026-11-29 |

### O1 assessment (2026-11-29)

- **As stated: not recommended.** Institutes would upload *real* patient data, which breaks the project's synthetic-only rule and brings legal duties (consent, data protection, sharing agreements, breach liability). Our best system still misses 8 of 105,050 PII characters on in-format synthetic dev data, and more is expected on unseen formats (test-OOD), so it is not safe for releasing data. De-identification also does not equal anonymisation: quasi-identifiers such as rare diagnosis, age and town remain.
- **Recommended reshape (Option A):** accounts with **redaction policies**.
  - An *institute admin* sets which entity types, which mode and which system apply.
  - A *user* of that institute redacts documents under that policy.
  - Documents are never stored; only an audit log of counts is kept.
  - Demo accounts and synthetic data only.
  - This shows authentication, roles, multi-tenancy and audit logging. Effort is about 3–4 sessions.
- **Smaller alternative (Option B):** single-user file upload with batch redaction and download (overlaps R8).
- **Timing:** after M2b → M8 → M11 → M12, as a v2 upgrade.

## Collected during the build (from experiments and reviews)

| # | Idea | Status | Where it came from |
|---|---|---|---|
| R1 | Regex name patterns that handle non-ASCII names (Zoë Núñez, Urdu script) | NEW | M7 CLI test, `docs/REDACTION.md` limitations |
| R2 | Pakistani / international origin kept in surrogate names | NEW | M7, `docs/REDACTION.md` |
| R3 | Better name linking in surrogates (a lone "Ayesha" linked to "Ayesha Khan"; emails linked when they appear before the name) | NEW | M7 review |
| R4 | DeBERTa variant in the web app (higher dev F1, 4 leaked chars) — needs ONNX export and a latency check | NEW | E-005, E-009 |
| R5 | Static int8 quantisation (calibrated on train), which is batch-invariant, unlike dynamic int8 | NEW | M9 review C1 |
| R6 | In-browser mode (WebAssembly) as an optional "nothing leaves your device" setting | NEW | E-009 browser probe |
| R7 | Per-client rate limiting for the public demo | NEW | `docs/WEB.md` not-implemented list |
| R8 | Upload a .txt/.docx file and download the redacted version | NEW | — |
| R9 | Side-by-side comparison view: what each system detects on the same note | NEW | — |
| R10 | Accessibility audit with a real screen reader / axe | NEW | `docs/WEB.md` not-verified list |
| R11 | Voice-memo (all-lowercase dictation) OOD notes: only 1 of 12 survived the first generation | DONE in ood-gen-v1.1 prompt (M2b review) — check the regenerated count | M2b generation |
| R12 | Second test-OOD generator model (not Qwen, which is also an evaluated system) and per-generator results | NEW | M2b review I7 |

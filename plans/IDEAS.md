# Ideas backlog

Add new ideas at the top of "Owner's ideas". Status: NEW · PLANNED · IN PROGRESS · DONE · LATER · DROPPED.

## Owner's ideas

| # | Idea | Status | Notes |
|---|---|---|---|
| O3 | Features from the owner's reference design: institutions upload datasets, saved items, access requests, a file library | DONE 2026-12-06 as synthetic-only uploads (owner decision) → [`005-institute-datasets.md`](005-institute-datasets.md) | 2026-12-06 |
| O2 | Dataset discovery SaaS: institutes upload datasets, researchers search, request access and download (brief: [`003-dataset-catalog-brief.md`](003-dataset-catalog-brief.md)) | PLANNED as a reshape → [`003-synthetic-dataset-catalog.md`](003-synthetic-dataset-catalog.md): catalog of synthetic data only, plus a workspace redesign. DONE 2026-12-01: Part A (redesign) and Part B (synthetic catalog) | 2026-12-01 |
| O1 | Login for users and institutes: institutes upload their data, users get data | DONE: Option A (server app), security-reviewed → [`001-institute-policies.md`](001-institute-policies.md) | 2026-11-29 |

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

### O2 assessment (2026-12-01)

- **As stated: not recommended.** This is the same core problem as O1, only larger. Institutes would upload real datasets, the server would store them, and researchers would download them. That breaks:
  - the synthetic-only rule;
  - plan 001's "documents are never stored" guarantee;
  - the reasons in the O1 assessment (legal duties, residual leaks, quasi-identifiers).
- **Keep:** the design direction (navy, tables first, honest states, a design system first) and the catalog experience (search, filters, detail tabs).
- **Recommended reshape:** plan 003.
  - **Part A:** redesign the existing workspace.
  - **Part B:** a catalog of PrivyMed's own synthetic corpora.
    - Every number comes from the manifests.
    - Only train and dev can be downloaded.
    - The test splits are sealed until Milestone 8.
- **Later:** D1. Institutes publish datasets that the server *generates* (synthetic by construction) rather than uploading files.

## Collected during the build (from experiments and reviews)

| # | Idea | Status | Where it came from |
|---|---|---|---|
| R18 | GROUP rule cues match only capitalised labels ("Religion: Shia" is caught, "religion: Shia" is not) in `regex_v2`; the model may still catch it. A rule change is a new model version, measured on dev | NEW | Batch v2.0 tests, 2026-12-22 |
| R1 | Regex name patterns that handle non-ASCII names (Zoë Núñez, Urdu script) | NEW | M7 CLI test, `docs/REDACTION.md` limitations |
| R2 | Pakistani / international origin kept in surrogate names | NEW | M7, `docs/REDACTION.md` |
| R3 | Better name linking in surrogates (a lone "Ayesha" linked to "Ayesha Khan"; emails linked when they appear before the name) | NEW | M7 review |
| R4 | DeBERTa variant in the web app (higher dev F1, 4 leaked chars) — needs ONNX export and a latency check | LATER: waits for task 3.8 (decision 2.5, `docs/MODEL_CHOICE.md`; its int8 export is broken, `reports/eval/v1.1/onnx_export_deberta_s42.json`) | E-005, E-009 |
| R5 | Static int8 quantisation (calibrated on train), which is batch-invariant, unlike dynamic int8 | NEW | M9 review C1 |
| R6 | In-browser mode (WebAssembly) as an optional "nothing leaves your device" setting | NEW | E-009 browser probe |
| R7 | Per-client rate limiting for the public demo | NEW | `docs/WEB.md` not-implemented list |
| R8 | Upload a .txt/.docx file and download the redacted version | NEW | — |
| R9 | Side-by-side comparison view: what each system detects on the same note | NEW | — |
| R10 | Accessibility audit with a real screen reader / axe | NEW | `docs/WEB.md` not-verified list |
| R11 | Voice-memo (all-lowercase dictation) OOD notes: only 1 of 12 survived the first generation | DONE in ood-gen-v1.1 prompt (M2b review) — check the regenerated count | M2b generation |
| R12 | Second test-OOD generator model (not Qwen, which is also an evaluated system) and per-generator results | NEW | M2b review I7 |
| R13 | Clinical codes as non-PII text in the generator (ICD-10 codes, ECG leads, lab codes) and retrain, so the model itself stops tagging them as ID; replaces or backs up the v1.1 shape filter. Needs a new evaluation set that contains such codes (train, dev and the spent test sets have none) | NEW (owner: option B, later version) | Launch plan 1.4, owner's note 2026-12-06 |
| R15 | Keep the full stop of a final initial ("Ayesha K."): `trim_boundaries` strips edge "." for every span, against the annotation guide (initials keep their stop). No leak; strict-boundary only; dev has no such gold name. Fix in the decoder and the browser port, as a new model version | NEW | Owner's check of rule D, 2026-12-07 |
| R14 | Roman-Urdu and Urdu-script names missed in the owner's note ("Beta Bilal", the Urdu name); belongs to launch plan task 4.5. Owner's real-browser check 2026-12-09: the in-browser int8 model labelled the Urdu name روبینہ as CNIC instead of PATIENT (the server hybrid misses it). No fix now | NEW | Owner's note 2026-12-06 |
| R16 | Users & roles: a red "Delete" on every row is visually loud; move row actions into a quiet per-row menu, with delete shown in red only inside it | DONE in release 1.2.5 | UI review for release 1.2.4, 2026-12-11 |
| R17 | Audit log: the "Types found" chips still wrap to two lines at 1440 px, so rows are tall; show the top types plus "+N", with the full list on hover or in a detail view | DONE in release 1.2.5 | UI review for release 1.2.4, 2026-12-11 |
| R19 | Sign-off for single documents inside the web app (now only for bulk jobs, `privymed-signoff`); needs a stored certificate per document, no text | NEW | Launch plan 3.3, 2026-12-22 |

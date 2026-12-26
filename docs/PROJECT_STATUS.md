# Project status

_Last updated: 2026-12-09 (Phase 2: security summary, CPU benchmark, model comparison)_

Binding plan from 2026-12-06: [plans/LAUNCH_PLAN.md](../plans/LAUNCH_PLAN.md). PrivyMed is now a business; phases, gates and open tasks live there.

## Environment
- Windows 11 Pro · Ryzen 7 170 (8C/16T) · 15.3 GB RAM · RTX 4050 Laptop 6 GB (driver 591.62, CUDA 13.1 capable) · 145 GB free
- Python 3.12.10 (uv 0.13.10) · Git 2.56.1 · Node 26.13.1 · GitHub CLI 2.106.0 (not logged in; git pushes via Git Credential Manager)
- Repository: https://github.com/abdu11ah11-code/privymedAI

## Completed
- **Milestone 0** — architecture and roadmap approved.
- **Milestone 1** — foundation: uv project, `Span`/`Document`/`Detector` contracts, I/O, config, tests, docs.
- **Milestone 2** — synthetic dataset engine, **v1 frozen**:
  - 29 template families (26 with PII across 9 document types, 3 entity-free), entity factory with format tags, offset-safe noise, same-patient bundles, hard cases.
  - Family-level constrained splits; per-split hospital/narrative pools; manifest with SHA-256.
  - `privymed-validate`: shape, BIO, duplicates (raw + structural), family-leak, identifier overlap, title shortcut stats.
  - Independent review: 0 critical, 5 important, 8 minor — all addressed (ADR-007).
- **Milestone 3** — evaluator and baselines:
  - `privymed.evaluation`: strict / boundary / partial / overlap, maximum-cardinality matching, leak rate, bootstrap CIs; seqeval cross-check (docs/EVALUATION.md).
  - `privymed-eval`: manifest verification, test-split allowlist + hash guard, dev-only sweeps, provenance (git dirty state, packages).
  - Baselines on **dev** (E-001, E-002, clean commit `a5c620b`): regex strict F1 0.980 [0.975, 0.984], leak 2.30%, ~0.4 ms/doc; Presidio strict F1 0.731 [0.722, 0.740], overlap 0.903, leak 13.48%, ~25 ms/doc.
  - Independent review: 1 critical (9 rule cues absent from train/dev, 5 from test templates — removed, now lint-tested), 5 important, minors — all fixed.

- **Milestone 4** — transformer token classifiers (dev only):
  - 3 models × 3 seeds on the RTX 4050 (bf16 training, fp32 master weights, fp32 inference). Dev strict F1: DistilBERT 0.9118 ± 0.0108, RoBERTa 0.9852 ± 0.0036, DeBERTa-v3 0.9931 ± 0.0069.
  - **RoBERTa primary** (`roberta_s7`, median seed: dev strict F1 0.984, 13 leaked characters in 9 of 600 docs), **DeBERTa pre-registered accuracy variant** (`deberta_s42`), in `configs/selected_models.yaml`.
  - Independent review: 0 critical, 3 important, 9 minor — all fixed; RoBERTa retrained after the merged-prefix label fix.

- **Milestone 5** — local LLM baseline (dev only): Qwen 3.5 4B via Ollama, prompt v2 (official), strict F1 0.959, leak 2.49% (comparable to regex 2.30%), 0 parse failures, 18/6,550 hallucinated mentions, ~4.5 s/doc. Independent review: 0 critical, 4 important, 7 minor — all addressed.

- **Milestone 6** — error analysis and hybrid (dev only, E-007): RoBERTa misses no dev span; 129/146 of its false positives are the "Y" in "Reply Y". Hybrid (RoBERTa + standalone-letter name filter + containing regex snap + regex additions): strict F1 0.994 [0.992, 0.996], 8 leaked characters (RoBERTa alone 0.984, 13). Pre-registered in `configs/selected_models.yaml`. Independent review: 0 critical, 3 important, minors — all fixed.
- **Milestone 7** — redaction engine (`docs/REDACTION.md`, E-008): mask / label / surrogate modes; text outside spans preserved byte-for-byte (property-tested); on dev gold spans 0 contract failures, 0 residual values or words in every mode, 2 surrogate date fallbacks. Independent review: 3 critical, 4 important, 10 minor — all fixed.
- **Milestone 9** — ONNX (`docs/ONNX.md`, E-009, dev, clean commit `7e568f0`): ONNX fp32 identical to PyTorch on all 600 dev documents, ~1.3x faster on CPU, 737 vs 1,262 MB peak memory without PyTorch; int8 4x smaller (125 MB), ~2.1x faster, 331 MB, but 18 vs 13 leaked characters (one hospital missed) despite higher F1, and batch-dependent (runs one window per call); browser WASM int8 p50 0.47 s/doc (1 thread). Independent review: 1 critical, 7 important, 11 minor — all fixed.
- **Plan 002 (web redesign phase 5)** — five server-enforced roles, sign-in by email, forced first-login password change, institutional applications with operator approval (`docs/WEB.md`, `docs/THREAT_MODEL.md`). Independent review (ECC security, Python and React reviewers): 0 critical, 6 important, 16 minor — fixed or documented as accepted risks. The new screens are NOT VERIFIED in a real browser or with a screen reader.
- **Plan 003 Part A (workspace redesign)** — navy design system (`docs/DESIGN.md`), role-specific overviews, readable and mobile-stacking tables, settings as explained choices; no API change. Three review passes on real screenshots (headless Edge, 1440/834/390 px). Independent React review: 0 critical, 2 high, 9 medium, 7 low; high and medium findings fixed. NOT VERIFIED: axe scan, screen reader, Firefox/Safari. Part B (synthetic dataset catalog) done: `privymed-catalog build` from the frozen manifests (sealed splits never opened), catalog pages, and hash-checked train/dev downloads; independent Python and React reviews fixed. Checked in headless Edge (1440/390 px, server and static builds).
- **Milestone 8** — one-time final evaluation (E-012, `reports/eval/final/m8_final.json`, clean commit `284dc24`, systems fingerprint unchanged since the test-OOD review began). Strict F1 test-ID / test-OOD: DeBERTa 0.995 / 0.852, hybrid 0.989 / 0.832, RoBERTa 0.985 / 0.807, Qwen LLM 0.930 / 0.820, regex 0.907 / 0.513, Presidio 0.679 / 0.5305. Missed PII characters on test-OOD: DeBERTa 1.0%, hybrid 1.2%, RoBERTa 1.3%, LLM 5.9%. Sensitivity analysis: rankings stable across the three golds (Kendall tau ≥ 0.867); the one swap (hybrid vs LLM on planted-only gold) is not distinguishable. test-OOD gold reviewed by Claude (Anthropic) under the documented protocol; a random sample of 20 notes checked by the owner, agreement 77.7%.
- **Plan 005 (institute datasets)** — synthetic dataset upload, file library, saved items and access requests on the server app (`docs/WEB.md`). Uploaded files are stored on disk; the synthetic declaration is recorded but not verifiable. Checked in headless Edge at 1440/834/390 px with seeded synthetic activity. NOT VERIFIED: screen reader, real devices, Firefox/Safari, concurrency at scale. Not on the static Space (no accounts there).
- **Landing page redesign** — rebuilt to the owner's brief and reference (`web/src/Landing.tsx`): real model output and real app screenshots only; final numbers tested against `m8_final.json`. Checked in headless Edge at 1440/834/390 px, light and dark. NOT VERIFIED: screen reader, real devices, Firefox/Safari. Not yet on the static Space.
- **Redesign Phase 7** — accessibility and layout QA: axe-core and overflow scan at 1440/834/390 px, light and dark (`web/scripts/a11y.mjs`, coverage in `docs/WEB.md`): 174 scans, 0 errors, 0 violations, 0 overflow after three fixes; keyboard path for adding entities. NOT VERIFIED: screen reader, real devices, Firefox/Safari, 200% zoom.
- **Plan 004 (redesign Phase 6)** — in-session review and correction with the original and redacted text side by side (`docs/WEB.md`). Checked in headless Edge at 1440/834/390 px. NOT VERIFIED: keyboard-only adding, screen readers, a real phone.
- **Milestone 12** — portfolio: README rewritten around the final results (a test checks every README results number against `m8_final.json`), results report `docs/REPORT.md`, owner notes `docs/PORTFOLIO.md`, screenshots in `docs/screenshots/`.
- **Milestone 10** — web application (`docs/WEB.md`): FastAPI + React, hybrid on ONNX (600/600 dev documents identical to the PyTorch hybrid, E-010), mask / label / surrogate modes; no request text in logs, errors or caches (exception firewall tested with a real uvicorn server). Independent review: 1 critical, 4 important, 10 minor — all fixed.

## Dataset status — v1 (frozen)
| Split | Docs | Spans | Families | SHA-256 (prefix) |
|---|---:|---:|---|---|
| train | 4000 | 44,747 | 19 | `ebbc51e340de` |
| dev | 600 | 6,835 | 5 | `f24482a85a49` |
| test_id | 1000 | 12,924 | 5 | `86edd0d5032c` |

- Generated from commit `03e0263` (clean tree). Manifest: `data/manifests/v1.json`. Report: `reports/data/v1_report.md`.
- Validation: **0 errors, 0 warnings**. Max structural similarity eval vs train: 0.088 (leak threshold 0.25).
- Regenerate: `uv run privymed-generate --config configs/data_v1.yaml` (byte-identical; verified twice).
- Test-OOD set `ood_v1`: frozen (201 notes, 2,638 gold spans; `data/manifests/ood_v1.json`).

## Known limitations (documented, not bugs)
- Test-ID is an *in-format* benchmark: all test formats occur in train (ADR-003 protocol).
- 71–80% of eval name *tokens* occur in train (whole strings 17–26%); name pools are not split.
- Per-type mix differs across splits; dev has ~3% ID spans (floor 2.5%; ceiling ~3.2% with current families).
- Mean document length ~80 words; subword token counts to be measured in M4.
- Ages > 89 are not annotated (out of schema).

## Tests
- Python, 2026-12-24, `pytest -m "not slow"` on a checkout without the local model files: 1189 passed, 78 skipped, 18 slow tests deselected (the slow spaCy tests were not run), and 1 failed: `test_accounts.py::test_admin_manages_users_and_sees_audit`, because `/api/redact` answered 503 ("system 'hybrid' is not available (no model)") and so wrote no audit row. It fails the same way on `main` in that checkout. Frontend (vitest): 52 passed at the last recorded run (not rerun). ruff, ruff format and mypy --strict clean.

## Model status
- Regex, Presidio, 9 transformer checkpoints and the Qwen LLM and the hybrid developed on dev only; the six pre-registered systems were evaluated once on both test sets at Milestone 8 (E-012). Checkpoints in `models/` (git-ignored; reproducible with `bash scripts/run_m4_grid.sh`). The test sets must not be used again for development.

## Deployment status
- Static Space (in-browser inference) and public model repo live (Milestone 11, `docs/DEPLOY.md`); the owner ran it in a real browser on 2026-12-09 (launch plan task 2.2).

## Next task
- **PKLI readiness (2026-12-22):** `privymed-batch` now runs model v2.0 like the server (it still ran v1.2, 9 types, after release 1.3.0); the demo preflight checks the v2.0 model file (it checked v1.2's); `privymed-pilot` is the validation kit for P4 and 3.8 (`docs/pilot/VALIDATION_KIT.md`), tried on synthetic notes only. Waiting for PKLI's approval and field list.
- **Release 1.3.0, detection model v2.0 (2026-12-18):** OpenMed PII Small hybrid, 19 types, the server default; v1.2 kept as `hybrid_v1`; in-browser demo on v2.0 since 2026-12-23 (E-024). PKLI P0 to P3 done. Next: PKLI P4 (validation on PKLI's approved notes, then the live demo; owner), and PKLI's official category list.
- **PKLI upgrade phase** (launch plan section "PKLI upgrade", unlocked by the owner 2026-12-16): P0 (demo preflight, scale benchmark) and P1 (bulk engine `privymed-batch`: JSONL, CSV and Excel, workers, resume, optional GPU, column policies, keyed pseudonyms; `docs/BATCH.md`) are done and merged 2026-12-17. One million synthetic CSV rows were measured at 3 h 03 min on the laptop GPU (`docs/SCALE_BENCHMARK.md`). Next: P2 (more categories) and P3 (model bake-off).
- Launch plan Phase 2 (research release), see [plans/LAUNCH_PLAN.md](../plans/LAUNCH_PLAN.md). Phase 1 is done. Task 1.4: detection model v1.1 (release 1.1.0), word snap and clinical-code filter; dev strict F1 0.9942 to 0.9961 (E-013); v1.1 has no test-set numbers. Task 1.5 done: dataset uploads are off in hospital deployments (`PRIVYMED_UPLOADS=0`, set in the Dockerfile; the Dockerfile also sets `PRIVYMED_REQUIRE_LOGIN=1`). Task 2.4 done: release 1.0.0, detection model v1.0 (= the Milestone 8 systems), shown in the API and UI; release notes in `docs/RELEASES.md`. Task 2.1 done: `docs/SECURITY_SUMMARY.md`. Task 2.3 done: E-014 CPU-only benchmark on the owner's laptop (not a server); the pilot server is measured in Phase 3 (task 3.1). Task 2.5 done (owner decision): keep the RoBERTa hybrid, re-compare on the pilot's held-out notes in 3.8 (`docs/MODEL_CHOICE.md`). Task 2.6 done: pilot pack in `docs/pilot/` with the owner's starting values and contact details. Task 2.2 done: public Space rebuilt with 1.1.0 / v1.1 and the new landing page (Space commit `8cbd632`); the owner's real-browser run is done. Release 1.2.0, detection model v1.2 (rule F, punctuation merge; E-015, dev only): in-browser int8 0.9927 to 0.9938, 18 to 13 missed characters; the public Space runs it since 2026-12-09. Release 1.2.1 fixed Copy inside the Hugging Face iframe and manual selection. Release 1.2.2 fixed the landing screenshots, which the CSP blocked on the Space. Release 1.2.3 fixed the policy entity tiles at medium widths (server app only). Release 1.2.4 polished the workspace (light neutral sidebar, 14 px text, level result panes) and corrected the landing page's model version. 1.2.4 is live on the Space (Space commit `86c6f55`), checked by `web/scripts/space_check.mjs` (7/7 pass). Tasks 2.7 (lawyer) and 2.8 (outreach, in progress) are the owner's; Gate 2 needs one signed pilot agreement.
- Optional: a screen-reader and real-device check by the owner.
- Static Space rebuilt from `09fe138` on 2026-12-06 (Space commit `0ef2503`), with review and correction and the Phase 7 fixes. Later rebuilt with release 1.2.4 (Space commit `86c6f55`); the owner's real-browser run was on 2026-12-09 with release 1.1.0 (launch plan 2.2); later rebuilds were checked by automated browser checks (see CHANGELOG).

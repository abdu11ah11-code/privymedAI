# Changelog

All notable changes to this project are documented here.

## [Unreleased]

### Changed (2026-12-23)
- **The public in-browser demo runs model v2.0 (19 types)** instead of v1.2 (9 types), with the server's rules. New: `privymed.onnx.web` (a 144 MB copy of the model), `scripts/export_browser_rules.py`, hybrid backend `onnx-web`. On v2 dev it misses 0.29% of identifier characters, the server 0.27% (E-024). `scripts/browser_parity.py` now checks v2.0.

### Added (branch `claude/phase3-pilot-features`, launch plan Phase 3)
- **Consistent invented values and date shifting per patient** (3.4): `privymed-batch --patient-field` and `--shift-dates`. One patient's records share the same invented values and one secret date shift, so intervals stay true. Computed from the job key; nothing is stored. A job that would copy real dates next to shifted ones stops.
- **Word and PDF input** (3.5): `privymed-docs` redacts a folder of `.docx`, `.pdf` and `.txt` files into new files without names, properties or images; signed-in users can upload Word and PDF files in the web app (`/api/extract`, nothing stored). OCR: NOT IMPLEMENTED. `docs/DOCUMENTS.md`. New optional dependency `pypdfium2` (group `documents`).
- **Reviewer sign-off** (3.3): `privymed-signoff` shows a random sample of a finished job, records what is still visible and writes a release certificate tied to the output's SHA-256; `verify` checks a file against it. `docs/SIGNOFF.md`.

### Changed (same branch)
- In tables, an unnamed column of full dates ("visit", "seen_on") was copied unchanged by the automatic policy. It is now redacted as `cell:DATE`.

### Fixed (2026-12-22)
- **`privymed-batch` ran the old model.** After release 1.3.0 the web app used model v2.0 (19 types), but the bulk tool still built the v1.2 hybrid (9 types), so passport numbers, IBANs, places, castes and religions had no detector in bulk jobs. `--system hybrid` is now model v2.0; `hybrid_v1` is the old one. A missing model stops the job. The report names the model version and the types left visible. **Files redacted in bulk before this fix should be redacted again.**
- Identifier columns for the v2 types (passport, NICOP, IBAN, account, vehicle, religion, sect, caste and others) are redacted whole. Place columns are labelled LOCATION (were ADDRESS), passport and NICOP columns GOV_ID (were ID and CNIC), so their pseudonym codes change. `patient_phone` is a phone column, not a name column.
- **Surrogate mode gave v2 types a street address**: a passport number, an IBAN, an age or a religion was replaced by an invented address. No original value leaked, but the text was wrong. Number types now keep their layout, a place becomes another city, and AGE, WEB, OCCUPATION, EMPLOYER and GROUP become a label.
- `scripts/demo_preflight.py` checked the SHA-256 of the v1.2 model although the server loads v2.0.

### Added (2026-12-22)
- `privymed-batch --also-redact AGE,OCCUPATION,EMPLOYER` hides the types left visible by default.
- **`privymed-pilot`** (PKLI P4, launch plan 3.8): marking page for hospital annotators, agreement between two annotators, settling their differences, a random development and held-out split, one guarded held-out measurement, and a counts-only validation report against the pilot proposal's targets. `docs/pilot/VALIDATION_KIT.md`.

### Changed (2026-12-22)
- Security summary, product sheet and demo script describe release 1.3.0 and model v2.0.

### Added (branch `pkli-p2-categories`, PKLI P2, in progress)
- **Entity categories v2 (draft)**, `docs/CATEGORIES_V2.md`: the 9 v1 types unchanged plus AGE, GOV_ID, FINANCIAL, VEHICLE, WEB, DEVICE_ID, LOCATION, OCCUPATION, EMPLOYER and GROUP (religion, sect, caste or biradari, ethnicity). Owner decisions 2026-12-17: ages, occupation and employer stay visible (off by default in a new policy); GROUP is hidden.
- The schema, evaluator, validation report, institute policy and web type lists know the new types. New types are appended after the v1 types, so the v1 label ids and the shipped model v1.2 are unchanged; v1 reports keep their exact shape (new types appear only when present). The LLM system keeps the v1 schema. No model detects the new types yet.

PKLI upgrade P0 and P1, merged into `main` on 2026-12-17 (launch plan section "PKLI upgrade"). Detection model v1.2 unchanged.

### Added
- **`privymed-batch`** (PKLI plan, Phase 1): streams JSONL, CSV or Excel in and out in chunks with constant memory, CPU worker processes, a checkpoint so a stopped job resumes where it stopped, and a counts-only report. CSV columns follow a per-column policy: auto-detected (identifier columns such as name, CNIC, phone, MRN and dates are redacted whole without the model; free-text columns go to the hybrid; the rest are kept) or set in a YAML file.
- **Pseudonym mode** (`--mode pseudonym`): keyed HMAC-SHA256 codes such as `[PATIENT_7f3a9c1e04b2d861]`; the same value gets the same code across rows, files and workers. The key comes from `PRIVYMED_PSEUDONYM_KEY` or `--key-file` and is never written to outputs, reports or logs.
- **Excel input and output** for `privymed-batch` (`.xlsx`, first sheet, through the optional `openpyxl`, group `excel`), and a token cap per model call (`--max-batch-tokens`) for long notes.
- **`docs/BATCH.md`**: user guide for bulk redaction. `scripts/benchmark_workers.py`: CPU worker-process throughput.
- **Optional GPU** for batch jobs: `--device cuda` (ONNX Runtime CUDA provider) from a separate environment made by `scripts/setup_gpu_env.ps1`; without CUDA it warns and runs on the CPU. The default install and the web app stay CPU-only.

### Changed
- **Review fixes** for `privymed-batch` (independent review of the Phase 1 branch): the automatic column policy is fail-safe (unknown columns with words in them go to the detector instead of being copied; camelCase and "...name" headers recognised); resume refuses changed settings or a different pseudonym key; pseudonym codes are 64 bits (were 40); JSONL fields that are not text and duplicate CSV headers stop the job; extra cells in ragged CSV rows are checked; no crash when a table has no text columns and several workers; long CSV cells allowed; Excel text starting with "=" stays text.
- **Length-bucketed batching** in the windowed token classifier: the windows of one call are sorted by token length before they are cut into batches, then put back in order. Measured on all 600 dev notes with `scripts/parity_dev.py`: batched spans equal one-note-per-call spans on CPU and on CUDA (0 notes differ). Detection results are unchanged (model v1.2).
- **Demo preflight** (`scripts/demo_preflight.py`, PKLI plan Phase 0): checks the environment, the port, the model files (SHA-256) and `web/dist`, starts the server with network access blocked, waits for the hybrid, redacts one synthetic note and prints READY. `docs/pilot/DEMO_DAY_CHECKLIST.md` lists the measured failure causes (a plain `uv run` needs github.com; port 8000 in use) and the fallback.
- **Scale benchmark** (`scripts/benchmark_scale.py`, `docs/SCALE_BENCHMARK.md`): the current hybrid on CPU (one note per call vs batched) and on the laptop GPU (CUDA, separate environment), on new synthetic notes, long notes and a 100,000-row synthetic CSV, with 1-million extrapolations. No detection change.

## [1.3.0] — 2026-12-18 (detection model v2.0, 19 types; PKLI upgrade P2 and P3)

### Added
- Model v2.0 as the server's default hybrid (OpenMed PII Small + v2 rules, rules G and H); 19 entity types; model v1.2 kept as `hybrid_v1`. See `docs/RELEASES.md`, `docs/MODEL_CHOICE.md`, `docs/MODEL_BAKEOFF.md` and E-016 to E-022 in `docs/EXPERIMENTS.md`.
- Synthetic dataset v2 with a held-out eval-v2 set, run once for the model bake-off.

## [1.2.5] — 2026-12-14 (interface follow-ups; detection model v1.2 unchanged)

### Changed
- **Users & roles (idea R16):** Delete is a quiet grey button with a bin icon that turns red on hover or keyboard focus.
- **Audit log and My activity (idea R17):** rows show the four most frequent entity types and a "+N more" / "Show fewer" toggle, so rows stay on one line.

## [1.2.4] — 2026-12-11 (interface polish; detection model v1.2 unchanged)

### Changed
- **Workspace look:** light neutral sidebar with only the current page coloured; compact menu that fits a 1440 x 900 screen; 14 px workspace text and 24 px page titles; "Process a document" on Overview is a plain panel instead of a dark banner; tables in panels line up with the panel title; smaller entity chips in tables; recent-activity rows stack on phones.

### Fixed
- **Process document:** the Detected and Redacted panes now start level.
- **Landing page:** said the app runs model v1.1; now v1.2.
- **Public Space** rebuilt with 1.2.4 (Space commit `86c6f55`); `space_check.mjs` passes all 7 lines.

## [1.2.3] — 2026-12-10 (frontend fix; detection model v1.2 unchanged)

### Fixed
- **Settings, institute policy:** the entity-type tiles no longer cut off or overlap their labels at medium widths (about 860-1100 px). The grid has at most 3 columns, each at least 170 px wide, and wraps when the panel is narrow. Checked at ten widths in headless Edge. The Space was not rebuilt, because the page exists only on the server app.

## [1.2.2] — 2026-12-09 (frontend fix; detection model v1.2 unchanged)

### Fixed
- **Landing-page screenshots on the public Space.** They were blocked by the static build's Content Security Policy, because the Space redirects binary files to its storage CDN. The fix adds `https://*.hf.co` to `img-src` (`web/vite.config.ts`). The images had been broken since the Space build of 1.1.0. Caching is not involved: the image bytes and names never changed.
- **New check:** `web/scripts/space_check.mjs` runs after each deploy. It checks every image, CSP violations and the footer release. It also redacts the synthetic fixture note in the live demo and checks that the Copy result is clean.
- **Public Space** rebuilt with 1.2.2 (Space commit `7874a48`). `space_check.mjs` passes all 7 lines: both images load at full size, the footer shows 1.2.2, the Copy result is clean through the real clipboard, and there are 0 CSP violations.

### Added
- `docs/pilot/LAWYER_BRIEF.md` (launch plan 2.7) and `docs/pilot/OUTREACH.md` (2.8): drafts for the owner. The lawyer brief asks the licence question (MIT now; stay MIT or move new code to another licence). The security summary and the product sheet now give release 1.2.1 / model v1.2.

## [1.2.1] — 2026-12-09 (frontend fix; detection model v1.2 unchanged)

### Fixed
- **Copy on the public Space.** Hugging Face's iframe blocks the Clipboard API, so Copy now falls back to a hidden text box with `execCommand("copy")` (`web/src/clipboard.ts`). If that also fails, the redacted text appears in a plain, selected, read-only box.
- **Manual selection.** Screen-reader labels inside highlighted text (class `sr-label`) can no longer be selected, so selecting by hand gives `[PATIENT_4]`, not `[PATIENT:[PATIENT_4]]`. Screen readers still read the labels; the announced labels are identical before and after the change.
- **Tests:**
  - `web/src/clipboard.test.ts`;
  - `web/scripts/copy_check.mjs`, which checks manual selection, Copy with the Clipboard API blocked, Copy with both methods blocked, Download, and the screen-reader labels, in headless Edge against the real clipboard. It fails on 1.2.0 and passes on 1.2.1 (`reports/ui/`).
- **Public Space** rebuilt with 1.2.1 (Space commit `50d39ac`).

## [1.2.0] — 2026-12-09 (detection model v1.2)

### Changed — detection model v1.2 (dev only, no test-set numbers)
- **Hybrid rule F (`punct_merge`).** Two spans of the same type separated only by `.` `-` `/` `@`, with no whitespace, are merged.
  - Why: the owner's real-browser check of the demo showed "rubina.qureshi68@example.com" as `[EMAIL_1].[EMAIL_2]`.
  - Where: on the server (`src/privymed/hybrid/fusion.py`) and in the browser (`web/src/infer/pipeline.ts`). `privymed-final` pins it off (v1.0 = Milestone 8).
- **Dev results (E-015):**
  - server hybrid unchanged (0.9961, 7 missed characters);
  - in-browser fp32 0.9950 to 0.9961 (12 to 7 missed);
  - in-browser int8 0.9927 to 0.9938 (18 to 13 missed).
- **Tests:** `tests/test_model_v12.py`, `web/src/infer/infer.test.ts`.
- **Idea R14** notes the Urdu name labelled CNIC by the int8 model.
- **Launch plan 2.2:** the owner's real-browser run is recorded.
- **Public Space:** rebuilt with 1.2.0 / v1.2 (Space commit `ddcd3b9`). The Space README and `docs/DEPLOY.md` give the v1.2 in-browser numbers.
- **Checked, no change needed:** Copy and Download give clean redacted text; the doubled labels the owner saw come from screen-reader labels picked up when selecting text on screen.

### Added — pilot material and security summary (launch plan 2.1, 2.3, 2.6)
- `docs/SECURITY_SUMMARY.md`: a short summary for a hospital IT head and ethics committee (where it runs, what is stored, logs, roles, accuracy, what is not implemented, questions before a pilot).
- `docs/pilot/`: product sheet, pilot proposal and demo script, drafts for the owner to edit. The pilot proposal splits the hospital's annotated notes into a development part and a locked held-out part that is measured once at the end.
- `scripts/benchmark_cpu.py`: CPU-only speed and memory benchmark of the hybrid on ONNX fp32 (RoBERTa and DeBERTa), labelled with the machine it ran on.
- Dev reports for DeBERTa with the v1.1 rules (`reports/eval/v1.1/`), for the 2.5 comparison.
- E-014, CPU-only benchmark on a laptop, not a server (`reports/eval/v1.1/cpu_benchmark.json`). The shipped hybrid, one note per call, 2 threads: about 13,400 dev-length notes per hour, peak 736 MB. DeBERTa is about as fast on CPU but uses 1,226 MB. The numbers are in `docs/SECURITY_SUMMARY.md` and `docs/DEPLOY.md`.
- `docs/MODEL_CHOICE.md`: evidence and the owner's decision for task 2.5. The product keeps the RoBERTa hybrid; both models are re-compared on the pilot's held-out notes (task 3.8).

### Changed
- Public Space rebuilt with release 1.1.0, detection model v1.1 and the new landing page (Space commit `8cbd632`, launch plan 2.2). The Space README and `docs/DEPLOY.md` now give the v1.1 in-browser numbers (E-013).
- Pilot pack (2.6) filled with the owner's starting values:
  - a free first pilot, 6 weeks;
  - about 200 notes, split into 100 development and 100 locked held-out;
  - targets of at most 2% missed identifier characters and at most 5% over-redaction;
  - weekday support with a reply within one working day;
  - liability set in the pilot agreement.

  The contact details are still for the owner to fill in.
- Idea R4 (DeBERTa in the web app) set to LATER; it waits for task 3.8.
- The Dockerfile (hospital install) sets `PRIVYMED_REQUIRE_LOGIN=1`; `tests/test_dockerfile.py` checks the three hospital settings.

## [1.1.0] — 2026-12-06 (detection model v1.1)

### Changed — detection model v1.1 (launch plan 1.4; dev only, no test-set numbers)
- Hybrid rule D (`word_snap`): a span edge inside a word moves to the word's edge. The tokenizer splits words into pieces and the model labelled the pieces differently ("Rubina j", "Mayo Hospital Lah" + "ore", "V" of "V6").
- Hybrid rule E (`code_filter`): ID spans shaped like ICD-10 codes or ECG leads are dropped.
- Both rules run on the server hybrid and in the in-browser pipeline (`web/src/infer/pipeline.ts`). `privymed-final` pins them off (v1.0 = Milestone 8).
- Dev (E-013): strict F1 0.9942 to 0.9961; missed PII characters 8 to 7. All of the change comes from rule D; rule E has nothing to act on in dev.
- The owner's note and the v1.0 output are regression fixtures (`tests/fixtures/`, `tests/test_model_v11.py`). The end-to-end test shows that v1.0 rules reproduce the owner's download byte for byte: the bug was in the model output, not in upload, offset conversion or download.
- Numbered-label limit documented (`docs/REDACTION.md`, Help page). Ideas R13 (clinical codes in the generator, then retrain) and R14 (Roman-Urdu and Urdu names) added.
- `scripts/browser_parity.py --reports DIR`, so v1.1 parity reports do not overwrite the v1.0 ones.

## [1.0.0] — 2026-12-06 (detection model v1.0)

### Added — versioning (launch plan 2.4)
- Release `1.0.0` and detection model `v1.0` (= the Milestone 8 systems). Single source `src/privymed/release.py`, repeated in `web/src/version.ts`; shown in `/api/health`, `/api/systems`, `model_version` on every redaction result, and the website and workspace footers (the static demo says "in-browser int8 variant"). Release notes per version in `docs/RELEASES.md`. `tests/test_release.py` checks that every copy agrees and that release notes exist for the current versions.

### Added — setting to turn dataset uploads off (launch plan 1.5)
- Owner decision: uploads are off in hospital deployments; the dataset library is for synthetic data on the demo only. The Dockerfile (on-premises install) sets `PRIVYMED_UPLOADS=0`.
- `PRIVYMED_UPLOADS` = `0`, `false`, `off` or `no` (any case): creating datasets and uploading files answer 403; `/api/me` reports `uploads`; the UI hides Upload dataset and Add files and the upload page explains why. Existing datasets and files stay browsable, downloadable and deletable. Documented in `docs/DEPLOY.md`, `docs/WEB.md`, `docs/THREAT_MODEL.md`. Tests: `test_uploads_can_be_turned_off`, `test_uploads_off_values`, `test_uploads_on_values`, `test_dockerfile_turns_uploads_off`; checked in headless Edge with uploads off.

### Added — institute datasets (plan 005)
- Institutes publish **synthetic** datasets on the server app; researchers at other institutes find, save and request them. Pages: Explore datasets, dataset detail (tabs), Saved, Access requests, Upload dataset (four-step wizard), File library (bulk delete). Owners and admins see pending requests on the Overview.
- API under `/api/library` (`library.py`, `library_routes.py`); new tables `datasets`, `dataset_files`, `saved_datasets`, `access_requests`; permissions `manage_datasets`, `decide_requests`, `request_access`; admin-log actions by id.
- The library is the first part of PrivyMed that stores text: uploaded files go to `PRIVYMED_FILES` on disk. Publishing needs a recorded "synthetic only" declaration, which PrivyMed cannot verify. Security page, landing page, `docs/WEB.md` and `docs/THREAT_MODEL.md` updated.
- `tests/test_plan005.py`: 26 tests. The upload wizard was driven end to end in headless Edge with synthetic train-split files; pages captured at 1440/834/390 px (not committed); axe scan extended to the new pages (`reports/ui/a11y_server.json`): 234 scans, 0 errors, 0 violations, 0 overflow.
- Independent review: 0 critical, 1 high (files added to a published dataset were downloadable without a new declaration: the dataset now returns to draft), 4 medium (deletes failing on Windows, uploads blocking the server, file names in proxy logs, an overbroad storage claim), plus low findings; all fixed or documented as accepted risks.

### Changed — public landing page redesign
- New landing page (`web/src/Landing.tsx`) to the owner's brief: hero with a real hybrid output on an invented note, the problem (regex vs hybrid on the same sentence), five steps, technology table from the final run, two real screenshots of the app, security and its limits, and a closing call to action.
- Simpler navigation (Product, How it works, Technology, Documentation, Demo), a quieter notice bar, new footer, shield logo.
- `tests/test_landing_numbers.py` checks every final-result number on the page against `m8_final.json`.
- Checked on screenshots at 1440/834/390 px in light and dark mode (two review passes; fixed blank screenshots, header colour, invisible step numbers in dark mode, product screenshots too small, cramped mobile footer).
- Independent review: 0 critical, 0 high, 3 medium (in-browser demo claim false on the server build; audit covers signed-in redactions only; the review screenshot showed a patient name un-redacted), 7 low; fixed, except screenshots load eagerly (kept so they appear in captures) and re-clicking the same section link does not scroll (pre-existing). The Security page now also says a reviewer can remove a detected name during review, so the policy cannot guarantee names are always redacted.
- Accessibility scan re-run after the redesign: 174 scans, 0 errors, 0 violations, 0 overflow.
- The public site is always light (the brief asks for white or warm-white pages); the signed-in workspace still follows the system light/dark setting. Public pages re-scanned with the system in dark mode: 90 scans, 0 violations, 0 overflow.

### Added — accessibility and layout QA (redesign Phase 7)
- Live on the static Space (rebuilt from `09fe138`, Space commit `0ef2503`).
- `web/scripts/a11y.mjs`: axe-core (WCAG A/AA) and overflow scan at three widths, light and dark (coverage in `docs/WEB.md`). Result (`reports/ui/a11y_server.json`): 174 scans, 0 errors, 0 violations, 0 overflow, after three fixes.
- Fixed: links inside running text are underlined (they were told apart by colour only); scrollable example documents are keyboard-focusable; the 404 page has a heading.
- Review tool: missed entities can be added by typing the text (keyboard path; whole-word matches only); review messages go to a live region that is always present; the out-of-date Redacted panel is marked with a dashed border instead of being dimmed.
- Independent review: 0 critical, 3 high (docs overstated coverage; a failed scan or blank page counted as clean; incomplete sign-in check), 3 medium, 3 low; fixed, and the hardened scan found the two extra problems above.

### Added — in-session review and correction (plan 004, redesign Phase 6)
- Live on the static Space (rebuilt from `5bdeea8`, Space commit `22b87bc`).
- The redaction tool shows Detected and Redacted side by side. Click a highlight to remove it, select missed text to add it, then **Apply corrections**; Copy/Download wait until corrections are applied. Nothing is stored.
- `POST /api/redact` accepts reviewed `spans` (at most 1,000) and skips detection; the institute policy still applies; responses say `reviewed`, and the audit log marks such redactions as reviewed (new `audit.reviewed` column, added automatically to existing databases).
- Independent review: 0 critical, 3 important (unmarked audit rows, hidden overlapping highlights, the selection bar shifting text mid-drag), 5 minor; all fixed except keyboard-only adding, which is documented as not supported.
- Landing page: "Human review & correction" is now Implemented.

### Changed — static Space rebuilt
- The public static Space was rebuilt from `571cd6c` (Space commit `9cef368`): the landing page now says six systems. The in-browser model and its dev results (E-011) are unchanged.

### Added — Milestone 12 portfolio
- README rewritten: final results table (checked against `reports/eval/final/m8_final.json` by `tests/test_readme_results.py`), live links, repository map, reproduction commands, demo screenshot.
- `docs/REPORT.md` (results report), `docs/PORTFOLIO.md` (resume bullets, interview questions), `docs/screenshots/`.

### Added — Milestone 8 final evaluation (E-012)
- `privymed-final` ran once on test-ID and test-OOD (clean commit `284dc24`, systems fingerprint unchanged). Report: `reports/eval/final/m8_final.json`. Strict F1 test-ID / test-OOD: DeBERTa 0.995 / 0.852, hybrid 0.989 / 0.832, RoBERTa 0.985 / 0.807, Qwen LLM 0.930 / 0.820, regex 0.907 / 0.513, Presidio 0.679 / 0.5305.
- Pre-registered sensitivity analysis: one pair ordered differently across the three test-OOD golds (hybrid vs LLM, planted-only gold), paired CI includes 0.
- Landing page: "six systems compared" (was "five"; DeBERTa is the sixth).
- Catalog: the frozen `ood_v1` release is listed as sealed with its document count.

### Changed — test-OOD review protocol v3 (owner decision, 2026-12-04)
- The full test-OOD review is done by Claude (Anthropic) with `scripts/ood_claude_review.py`. It shows notes as the UI does: no flag sources and no audit labels. Each review record says who decided it (`reviewer`, `reviewer_model`).
- The owner's blind labels on the 20-note stratified sample are an independent audit:
  - they are never shown to the reviewer as flags;
  - disagreements are reported, not adjudicated into the gold;
  - the blind screen now receives the note text only;
  - audit labels may follow the review.
- Wording on every test-OOD result: "Gold labels reviewed by Claude (Anthropic) under the documented protocol; a random sample of 20 notes checked by the owner, agreement X%". The manifest records the protocol, the reviewer and the audit.
- Fixed: in the review UI a triple-click selected the whole note, and that one span then blocked every other label (the first owner audit saved one whole-note span per note and was discarded). Selections over 100 characters or across a line break are now refused in the UI and by the server (longest train/dev gold span: 69 characters). Saving an audit note with no labels asks first. The page is served with `Cache-Control: no-store`, so an open browser gets fixes.
- test-OOD frozen (`data/manifests/ood_v1.json`): 201 notes, 2,638 gold spans. Owner audit of the 20-note blind sample: agreement 77.7% (strict F1; precision 0.827, recall 0.733), from `reports/data/ood_v1_review.json`. Breakdown of the 247 audited gold spans (`scripts/ood_audit_breakdown.py`): 181 exact, 24 boundary only (14 of them STAFF), 6 label only, 2 both, 34 not marked by the owner (16 of them a repeat of text the owner marked elsewhere in the note); 5 owner spans outside the gold.
- Claude's review of all 201 notes is complete; the labelling conventions it applied where the annotation guide left a case open are listed in `docs/OOD.md`. The review file itself stays out of git (backed up separately). The owner's audit (18 of 20 notes left) and the freeze are still to do.

### Changed — test-OOD review protocol (before the review starts)
- The review UI no longer shows which system or pattern proposed a flag. The sources are saved with each decision (`flag_sources`).
- The 20 blind-pass notes are stratified by style with seed 4242: a round-robin over the styles in a seeded order, with a seeded choice within each style. `freeze` records the seed, the method, the ids and the per-style counts.
- Frozen-systems rule:
  - the first saved decision records a fingerprint of every evaluated system (code, `selected_models.yaml`, named checkpoints, ONNX export);
  - `freeze` refuses if it changed, and writes it to the manifest.
- `freeze` also writes planted-only and planted+review-adds versions of the gold, guarded like the test set, for a pre-registered Milestone 8 sensitivity analysis (docs/EVALUATION.md).
- `ood.note_plan` (the generator's value drawing, now shared) and `scripts/ood_dropped_breakdown.py`:
  - dropped notes by style: voice memo 11, four other styles 1 each;
  - planted-value formats: 50.0% new in dropped notes vs 49.8% in kept notes;
  - reported in `reports/data/ood_v1_dropped.json`.
- docs/OOD.md: the hidden sources, blind-sample selection, the frozen-systems rule, the dropped-notes breakdown and the voice-memo reporting rule.

### Security — sign-in hardening and operator password reset
- Per-account sign-in budget keyed by user id: a username and its email share one budget. Unknown identifiers are keyed by a hash of the lower-cased identifier, so the limiter reveals nothing about which usernames exist. After 10 failures in an hour from any addresses, each try waits 30 s, doubling up to 15 min. Refusals are 429 with `Retry-After`, with no hashing and no sleeping in the request.
- A one-time warning, with no address, when `X-Forwarded-For` arrives but `PRIVYMED_FORWARDED_ALLOW_IPS` is unset.
- `privymed-admin reset-password --username X` (owners included):
  - sets a `secrets`-generated temporary password, printed once;
  - forces a change at the next sign-in and ends all sessions;
  - restarts the sign-in failure budget (`users.auth_epoch`, migrated on start-up);
  - logs `password_reset` with the operator as actor and the user id as target.
- A start-up warning when the server listens on a non-loopback address with `PRIVYMED_SECURE_COOKIES` off. The default stays off for local HTTP.
- Tests: `tests/test_signin_hardening.py` (24). Three mutations were checked: keying by the typed name, dropping the per-account budget, and a reset that keeps old failures.

### Added — plan 003 Part B (synthetic dataset catalog)
- `privymed-catalog build` (`privymed.catalog`) writes `web/src/static/catalog.json` from the frozen manifests.
  - It opens only train and dev, after checking their hashes and totals against the manifest.
  - Sealed test-ID and the test-OOD drafts contribute only their manifest totals and hash. Their files are never opened (tested with a spy) and their family names are not copied.
- Catalog pages on the public site and in the workspace:
  - the datasets table and 24 template families, with search, filters, sort and URL state;
  - a dataset page with the span distribution, families, noise profiles, provenance and access;
  - a family page with one example document.
  - Tests guard against hard-coded numbers in the page source.
- `GET /api/datasets/available` and `GET /api/datasets/{id}/download`:
  - train and dev only, and only while the file matches its hash;
  - a sign-in is required when `PRIVYMED_REQUIRE_LOGIN=1`;
  - deployments without data serve nothing instead of failing.
- Independent review by the ECC `python-reviewer` (0 critical, 2 high, 7 medium) and `react-reviewer` (0 critical, 2 high, 7 medium, 7 low). All high and medium findings are fixed with tests. The main ones:
  - the API could fail to start without a repository root;
  - openness was decided by a substring and is now an explicit allowlist, with open paths refused when they match a sealed file;
  - failed manifest loads now fail closed, and the hash cache is bounded;
  - downloads are gated by the login flag;
  - search is debounced, and focus is kept when a filter chip is removed;
  - URL parameters are validated;
  - two copy claims that were not backed by tests or data were reworded.

### Changed — plan 003 Part A (workspace redesign; no API or behaviour change)
- Navy design system (`docs/DESIGN.md`): new tokens, with every text colour pair at 4.5:1 or better (`scripts/contrast.py`, 26 pairs); a brand mark showing a redacted line of text; the institute and account in a navy sidebar; a mobile top bar and drawer (focus moves in, Escape closes, focus returns, hidden when closed).
- Each role has its own Overview: the main action, "Needs attention" (accounts awaiting a password change, entity types the policy leaves in), recent activity, the policy in effect and totals. Every value comes from existing endpoints.
- Readable audit, activity and users tables, which stack into labelled records below 640 px; a redaction / admin-actions switch in the audit log; entity chips that carry colour in a small square.
- Settings and policy as labelled sections: entity-type tiles, radio choices that explain their effect (system figures from E-001, E-007 and E-009), and a save bar with discard and a visible save error. Viewers get a read-only policy.
- Users: a labelled add-user form and role descriptions. Process: a policy bar above the editor and an empty state that explains the steps. Sign-in: the form beside what happens to submitted text. Reports: entity distribution bars.
- Independent review (ECC `react-reviewer`): 0 critical, 2 high (a policy save error hidden while the form had unsaved changes; drawer keyboard handling), 9 medium, 7 low. All high and medium findings and the low ones with user impact are fixed. Accepted: the overview fetches activity twice for researchers, and panels stay `section` elements.

### Added — plan 002 (web redesign phase 5)
- Five roles (owner, admin, reviewer, researcher, viewer) enforced through one permission table; `/api/me` returns permissions; `/api/institute/summary` (counts only) for viewers.
- Sign-in by username or email; forced first-login password change and `POST /api/auth/password` (ends every session); `privymed-admin create-user --email --temporary`.
- Institutional applications: 6-step wizard (`#/apply`), one-time status token (`#/apply/status`), operator decisions with `privymed-admin applications list|show|approve|reject|delete`.
- Migration of plan 001 databases (`user` → `researcher`), with rollback on failure.

### Fixed — plan 002 independent review (ECC security, Python and React reviewers)
- Security: 0 critical, 1 important (per-account sign-in limit skipped for emails over 64 characters), 4 minor. Python: 0 critical, 2 important (non-atomic approval, migration without rollback), 5 minor. React: 0 critical, 3 important (focus after submit and between steps, one-time token lost without warning), 7 minor. All fixed or documented as accepted risks in `docs/THREAT_MODEL.md`, with regression tests.

### Added — Milestone 11 and plan 001, plus the web redesign
- Public model repo and static Space with in-browser inference: JS tokenizer and pipeline, parity on dev (E-011); Dockerfile and a SHA-checked model fetch for server hosting.
- Institute accounts (plan 001), security-reviewed: roles, policies, audit, admin log, `PRIVYMED_REQUIRE_LOGIN`; `docs/THREAT_MODEL.md`.
- Web redesign: design system, router, public site with Implemented/Planned labels and only measured results, and a workspace shell.

### Added — Milestone 10
- Web application: `privymed.api` (FastAPI, `privymed-serve`) and `web/` (React + TypeScript, Vite); `HybridDetector(backend="onnx")` and a shared model session; `scripts/compare_predictions.py`; experiment E-010; `docs/WEB.md`; `api` dependency group.

### Fixed — Milestone 10 independent review
- `PrivacyGuard` middleware (exception firewall, streaming body limit, own query-free access log, headers on every response); bounded concurrency and a 10,000-character limit; lone surrogates rejected; stronger validation, firewall, chunked-body, 503 and warm-up tests; stricter CSP and Swagger UI disabled; frontend stale-state, error boundary, accessibility and error-message fixes.

### Added — Milestone 9
- `WindowedTokenClassifier` shared by PyTorch and ONNX Runtime; `privymed-onnx-export` (fp32 + dynamic int8, parity record); `OnnxDetector` (`--system onnx`); `scripts/benchmark_inference.py`; browser probe (`tools/browser_bench`, `scripts/browser_feasibility.py`); `onnx` dependency group; experiment E-009; `docs/ONNX.md`.

### Fixed — Milestone 9 independent review
- int8 runs one window per call (dynamic quantisation is batch-dependent); `WindowTokenizer` removes the PyTorch/transformers import from the ONNX path; dirty check covers `scripts/` and `tools/`; benchmark uses shuffled rounds, linear percentiles, per-type leak and missed vs. partly-exposed spans; registry-derived export dir with source-hash check; mypy covers `scripts/`; browser token ids in a deleted temp dir.

### Fixed
- Scripts that read RoBERTa dev predictions now use the registry-default run name `transformer_v1_dev` (they were reading a stale `_roberta_s7` file; same checkpoint, identical predictions).

### Added — Milestone 7
- `privymed.redaction`: mask / label / surrogate redaction with overlap merging and offset records; surrogate generator (consistent per document, format-preserving, date shifting, avoid list, 256-bit default seed); `privymed-redact` CLI (bytes in/out, counts-only logging); `hypothesis` property tests; `scripts/redaction_check.py`; experiment E-008; `docs/REDACTION.md`.

### Fixed — Milestone 7 independent review
- No leak through merged or over-extended spans in surrogate mode; byte-exact CLI (CRLF, UTF-8 stdin); unguessable seed and date shift; place-word avoid list; date overflow fallback; ten minor surrogate-quality fixes.

### Fixed — Milestone 6 independent review
- Rule B snaps only to a containing regex span; rule A keeps split-off initials; strict boolean flags in `privymed-eval`; transformer/hybrid checkpoints come from `configs/selected_models.yaml` and reports record the weights SHA-256; `scripts/ablate_hybrid_offline.py` reproduces every ablation and superseded rule version; error-taxonomy semantics in `docs/EVALUATION.md`.

### Added — Milestone 6
- Saved predictions per run; `privymed-errors` (error taxonomy, complementarity); hybrid detector (RoBERTa + standalone-letter name filter + regex boundary snap + regex additions) with ablations; experiment E-007; hybrid configuration pre-registered in `configs/selected_models.yaml`.

### Fixed — Milestone 5 independent review
- Prompt v2 (guide boundary rules, convention- and family-diverse few-shot examples); shared `strip_leading_title`; raw outputs and prompt text saved per run; near-miss and truncation counters; output-length cap; LLM params forwarded and unknown keys rejected; reports store exact `leaked_chars` / `gold_chars`; `scripts/analyze_llm_misses.py`.

### Added — Milestone 5
- Local LLM baseline: `llm/mapping.py` (string-to-offset mapping and output accounting), `llm/prompt.py` (guide-based instructions, JSON schema, train-only deterministic few-shot examples), `LLMDetector` (Ollama, localhost only), registered in `privymed-eval`. Experiment E-006.
- Runner resets detector statistics after warm-up; leading titles stripped from LLM names.

### Added — Milestone 4
- CUDA training environment (`train` group); subword alignment (label-all-subwords, merged-prefix rule, `clean_offsets`); windowed encoding and inference; `privymed-train` (bf16 autocast, fp32 master weights, dev span-F1 selection, run records); `TransformerDetector`; `scripts/run_m4_grid.sh`.
- Experiments E-003..E-005 (3 models × 3 seeds); RoBERTa primary, DeBERTa pre-registered variant (`configs/selected_models.yaml`).

### Fixed — Milestone 4 (incl. independent review)
- DeBERTa: fp16-stored weights loaded as fp32 (NaN loss), batch 4×4 (GPU memory spill), SentencePiece offsets.
- RoBERTa merged-prefix tokens labelled and trimmed (322 train spans were unrepresentable); RoBERTa retrained.
- fp32 inference (bf16 predictions depended on document order / batch size); exact reload parity.
- Run records: package versions, data hashes, weight dtype, merged-prefix counts; grid stops on failure; per-document latency sampling.

### Fixed — Milestone 3 independent review
- Removed 9 rule cues absent from train/dev (5 from test_id templates); shared `detectors/cues.py` with a train/dev occurrence lint test.
- Presidio keeps balanced parentheses (PHONE strict F1 0.917 → 0.980 on dev); docstring discloses shared cue logic.
- Maximum-cardinality span matching (Hungarian), brute-force tested.
- Test guard: train/dev allowlist plus hash check against all manifests' test files.
- Reports record git dirty state and package versions; sweeps carry provenance; `baselines` is a default uv group.

### Added — Milestone 3
- 3.1 `privymed.evaluation`: four matching modes, one-to-one greedy matching, leak rate, document bootstrap CIs; `docs/EVALUATION.md`; seqeval cross-check test.
- 3.2 `RegexDetector` baseline with unit tests for guide examples and hard negatives.
- 3.3 `PresidioDetector` (Presidio + spaCy `en_core_web_lg`) configured for the schema; custom CNIC and record-ID recognizers; `baselines` dependency group.
- 3.4 `privymed-eval` CLI: manifest verification, test-split guard, `--param`, dev-only `--sweep`, latency and throughput reporting.
- Experiments E-001 (regex) and E-002 (Presidio) on dev.

### Added — Milestone 2 (in progress)
- 2.1 `EntityFactory`: seeded generators for all 9 entity types with per-value format tags; annotation guide.
- 2.2 Template engine (`TextBuilder`, `NoteContext`, `TemplateFamily`, `generate_document`): labels correct by construction, consistent per-note cast, DOB/age/date-order coherence, non-annotated distractor fillers, SHA-256 per-document seeds.
- `Span.fmt` optional field carrying the gold surface-format tag.
- 2.3 24 template families over 9 document types (discharge, OPD, referral, prescription, lab, appointment, admission, progress, radiology) in formal, shorthand, form, bullet, prose, SMS, email, table and key-value styles; template lint tests; multi-patient lists; age-plausible relatives.

- 2.4 Hard cases and realism: `generate_bundle` (multi-document same-patient records), entity-free narrative paragraphs, `adm_insurance` / `appt_booking` contact-heavy families, CSV comma-adjacent entities, `edu_leaflet` / `protocol_note` entity-free families, ambiguous word-names, shared doctor/patient surnames, offset-safe noise module (`noise.py`) with per-document profiles on an independent RNG stream.

- 2.5 `dataset.py`: `DataConfig`, constrained seeded family-level split assignment, same-split bundles, `privymed-generate` CLI, SHA-256 manifest with git commit + Faker version, `verify_manifest`, clean-tree guard; `admin_memo` third entity-free family; `configs/data_proto.yaml`, `configs/data_v1.yaml`; ADR-006.

- 2.6 `bio.py` (span↔BIO, alignment errors), `validation.py` + `privymed-validate` (shape rules, BIO round-trip, MinHash near-duplicates, identifier overlap, unseen formats, stats report); per-split hospital-core and narrative pools; `entity_free_ratio`.

### Fixed — Milestone 2 independent review (ADR-007)
- PATIENT/STAFF title shortcut: randomised staff titles at render time, doctor-patients; validator reports title statistics.
- Validator: family-vs-manifest leak check, calibrated structural near-duplicate check (catches a simulated 50-doc leak), doc_id collisions reported instead of crashing, token-level identifier overlap.
- Per-split minimum entity-type share (2.5%) in split assignment.
- Annotation guide: field labels ending in `:`/`=` are never part of ID/CNIC spans.
- Pools: 14 more name-word negatives, 23 more hospital cores, building words disjoint from hospital cores.
- Bundle parts redraw fillers; case noise tagged `+case`; manifest records Python version and `uv.lock` hash; dirty check covers `pyproject.toml`/`uv.lock`.
- Unlabelled-PII regression scan (masked text has no phone/CNIC/email/year shapes).

### Added — Milestone 1
- Milestone 1 foundation: uv-managed Python 3.12 project, `src/` layout package `privymed`.
- Core data contracts: `EntityType` (9-type schema), `Span`, `Document` with gold-annotation validation.
- `Detector` abstract base class — the common interface for all detection systems.
- JSONL document I/O, typed YAML config loader, logging setup, seeding helper.
- Test suite, ruff, mypy (strict) configuration.
- Project documentation: architecture, roadmap, experiments log, project status, CLAUDE.md.

### Fixed (from Milestone 1 independent review)
- `Span.key` / `Span.range` for matching (object equality includes score/source).
- `Detector.detect` stamps `source` with the detector's `name`; `name` enforced on subclasses; fully deterministic sort.
- Strict int offsets; zero-width / BOM characters rejected at span boundaries; whitespace-only spans rejected.
- `Document.with_spans` re-validating copy helper; metadata allows str/int/float/bool.
- Atomic JSONL writes; duplicate `doc_id` detection on read and write.
- Config paths resolve against repo root; seed bounded to 32 bits.
- `repro`: removed ineffective runtime `PYTHONHASHSEED`, added `check_hash_seed`, optional deterministic torch mode, tolerate CUDA DLL `OSError`.
- `.gitignore`: allow-list for `data/`, more weight formats, tracker dirs, secret-file patterns; narrowed over-broad `*token*.txt`.

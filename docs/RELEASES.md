# Release notes

PrivyMed carries two version numbers (launch plan task 2.4):

- **Release** (for example `1.1.0`): the application as a whole, in semantic versioning. Same as the package version in `pyproject.toml`; full change list in `CHANGELOG.md`.
- **Detection model** (for example `v1.1`): the detectors, rules, prompts and checkpoints. A change to any of them is a new model version (`v1.1`, ...), developed and evaluated on dev only. The test sets were used once, at Milestone 8, and are spent, so an accuracy claim for a model after v1.0 needs a new evaluation set (launch plan rule 2, task 3.8).

Both are shown in the API (`/api/health`, `/api/systems`, and `model_version` on every redaction result) and in the footer of the website and the workspace. The single source is `src/privymed/release.py`; `web/src/version.ts` repeats it and `tests/test_release.py` checks that every copy agrees.

## 1.3.0, detection model v2.0 (2026-12-18)

**A new detection model for the PKLI upgrade: 19 entity types instead of 9.** Branch `pkli-p2-categories`; owner decision 2026-12-18 (`docs/MODEL_CHOICE.md`).

- **Model v2.0** is OpenMed PII SuperClinical Small (Apache-2.0, `NOTICE`) fine-tuned on synthetic dataset v2, inside the v2 hybrid: the v2 rules (`regex_v2`), rule G (rule labels win for look-alike numbers such as NICOP vs CNIC) and rule H (splits "Christian / Shia").
- **New types** (`docs/CATEGORIES_V2.md`): AGE, GOV_ID, FINANCIAL, VEHICLE, WEB, DEVICE_ID, LOCATION, OCCUPATION, EMPLOYER and GROUP (religion, sect, caste or biradari, ethnicity). A new institute policy redacts all of them except AGE, OCCUPATION and EMPLOYER (owner decision). **A policy saved before 1.3.0** (only the 9 v1 types) also redacts the new types that are on by default when it runs model v2.0, so nothing it used to hide becomes visible (a NICOP number is now GOV_ID, not CNIC); an admin can change this in Settings.
- **Measured:** on the held-out synthetic eval-v2 set, run once (E-020), strict F1 0.976 and 74 of 260,883 identifier characters of the default-redacted types left visible, before rule H. Rule H was added afterwards and measured on dev only (GROUP F1 0.613 to 0.928, E-021). Synthetic data only; no real notes yet (PKLI P4).
- **Model v1.2 stays available** as the system "Hybrid v1.2" (`hybrid_v1`); the RoBERTa-only and regex systems are unchanged. Every redaction result names the model version that produced it.
- **The in-browser demo stays on v1.2:** the int8 version of v2.0 left 1.08% of identifier characters visible on dev, against 0.29% for fp32 (E-022). **Changed 2026-12-23:** the demo now runs v2.0 with all 19 types, using a copy with int8 stored weights and fp32 arithmetic (0.29% missed on dev, against 0.27% for the server; E-024).
- **Deployment:** the server needs `models/onnx/openmed_small_v2_s42` (ONNX fp32, 566 MB); `scripts/fetch_model.py` and the Docker image fetch it from `PRIVYMED_MODEL_V2_REPO` / `PRIVYMED_MODEL_V2_URL` when set and verify its SHA-256, also offline (`docs/DEPLOY.md`); it is published at https://huggingface.co/faceabdu11aahh/privymed-openmed-v2-onnx (owner approval 2026-12-18), and the Dockerfile points to it. Without the v2.0 model the default "hybrid" is served by model v1.2 (`hybrid_v1`), and the result says so.

## 1.2.5, detection model v1.2 (2026-12-14)

**Interface follow-ups R16 and R17 from the 1.2.4 review; the detection model is unchanged (v1.2).**

- **Users & roles (R16):** each removable account's Delete is a grey button with a bin icon. It turns red only on hover or keyboard focus, so the table is no longer a column of red. The idea proposed a per-row menu, but Delete is the only row action, so a menu would add a click and nothing else. The confirmation dialog is unchanged.
- **Audit log and My activity (R17):** a row shows its four most frequent entity types, then a "+N more" button. The button toggles between "+N more" and "Show fewer" and keeps keyboard focus; it has `aria-expanded` and a label such as "Show 3 more entity types". A single extra type is shown rather than hidden behind "+1 more". Rows of the demo note are 49 px high instead of 73 px.
- **Checked:**
  - **Unit tests:** `web/src/chips.test.ts` (order by count, ties in schema order, the cut-off, no "+1 more").
  - **Headless Edge:** Delete is grey at rest and red on hover and after a real Tab key press; "+3 more" reveals 7 chips on Enter, "Show fewer" returns to 4, and focus stays on the button both times. Screenshots at desktop and phone, light and dark.
  - **Accessibility scan:** 222 views passed, with 0 violations and 0 page overflow (`reports/ui/a11y_server_1.2.5.json`). The other 12 could not run, because the test database had no datasets.
  - **Public Space:** not rebuilt; both pages exist only on the server app.

## 1.2.4, detection model v1.2 (2026-12-11)

**Interface polish on the server app; the detection model is unchanged (v1.2).** Asked for by the owner: make the workspace look like a professional work tool. The direction follows common guidance for data-heavy B2B tools: a neutral base, one accent colour kept for meaning, hairline borders, a compact type scale and aligned tables.

- **Sidebar:** light and neutral instead of dark navy; only the current page is coloured. Items are more compact, so the whole menu, Help and the account fit on a 1440 x 900 screen without scrolling. The phone top bar matches.
- **Type and spacing:** workspace text 14 px (was 15), page titles 24 px (was 26), less space above the page title.
- **Overview:** "Process a document" is a plain panel with the one primary button, not a dark banner. On phones, recent-activity rows put the time under the action instead of squeezing it into two lines.
- **Process document:** the Detected and Redacted panes start level (an empty status line had pushed Detected down 16 px).
- **Tables in panels** line up with the panel title; entity chips in tables are smaller, so audit-log rows are shorter.
- **Landing page:** the technology section said the app runs v1.1; it now says v1.2, with three boundary fixes measured on development data only.
- **Checked:**
  - **Screenshots** in headless Edge of the main pages at desktop, tablet and phone sizes, light and dark, on the throwaway test database.
  - **Accessibility scan:** 222 views passed, with 0 violations and 0 page overflow. The other 12 could not run, because the test database had no datasets.
  - **Public Space:** rebuilt with 1.2.4 (Space commit `86c6f55`). `space_check.mjs` passes all 7 lines: both images load, the footer shows 1.2.4, the Copy result is clean through the real clipboard, and there are 0 CSP violations.

## 1.2.3, detection model v1.2 (2026-12-10)

**Frontend fix on the server app; the detection model is unchanged (v1.2).** Found by the owner in a real browser.

- **Problem:** on Settings, the institute policy's entity-type tiles kept three columns however narrow the settings panel got. Between about 860 and 1100 px wide, the tiles shrank to 77-145 px, and labels such as "PATIENT always", "ADDRESS" and "HOSPITAL" were cut off or ran into the next tile.
- **Fix:** at most three columns, but no tile narrower than 170 px; tiles wrap to two columns or one when the panel is narrow (`web/src/styles.css`).
- **Checked:**
  - **Tiles:** in headless Edge, dark mode, at ten widths from 390 to 1440 px, labels overflowed at 1024, 960 and 861 px before the fix and at no width after it.
  - **Accessibility scan:** 222 views passed, with 0 violations and 0 page overflow. The other 12 could not run, because the test database had no datasets.
  - **Public Space:** the Settings page exists only on the server app, so the Space was not rebuilt.

## 1.2.2, detection model v1.2 (2026-12-09)

**Frontend fix for the public Space; the detection model is unchanged (v1.2).**

- **Problem:** the two landing-page screenshots never displayed on the public Space, from the first build that had them (Space commit `8cbd632`, release 1.1.0) to 1.2.1. They loaded fine locally.
- **Cause:** the Space serves binary files by redirecting to Hugging Face's storage CDN (`us.aws.cdn.hf.co`). The static build's Content Security Policy allowed images only from the page's own origin (`img-src 'self' data:`), and browsers apply the policy to the redirect target as well. `fetch()` of the same URL worked, because `connect-src` already allowed `https://*.hf.co`.
- **Ruled out:**
  - **The files and their headers:** the files are byte-identical to the build, the content type is `image/webp`, there is no content encoding, and no COEP/CORP header is involved.
  - **Caching:** the Space hop is `no-store`, and the stored hash of each image is the same in every Space commit since `8cbd632`. Vite's content-hashed asset names are therefore unchanged and correct.
- **Fix:** `img-src 'self' data: https://*.hf.co` in the static build only. The server app's policy is unchanged.
- **Checked:**
  - **Before deploying:** in a fresh headless Edge profile on the live Space, both images load at full size with only that line changed, and fail without it.
  - **After every deploy:** `web/scripts/space_check.mjs` checks every image, CSP violations and the footer. It fails on 1.2.1 and must pass on 1.2.2.

## 1.2.1, detection model v1.2 (2026-12-09)

**Frontend fix; the detection model is unchanged (v1.2), so its numbers are those of 1.2.0.** Found in the owner's real-browser check of the public demo.

| Problem in 1.2.0 | Fix in 1.2.1 |
|---|---|
| On the public Space, Copy said "Copy failed — select and copy manually". The Space runs inside Hugging Face's iframe, which blocks the Clipboard API. Copy worked on the local server | If the Clipboard API fails, Copy uses a hidden text box and the browser's copy command. If that also fails, the redacted text appears in a plain, selected text box to copy with Ctrl+C |
| Selecting the highlighted text by hand copied the screen-reader labels too: `[PATIENT:[PATIENT_4]]` instead of `[PATIENT_4]` | The labels can no longer be selected (`user-select: none`). Screen readers still read them |

**Checked:**
- **In a real browser engine:** `web/scripts/copy_check.mjs`, headless Edge, reading the real clipboard. On 1.2.0 it fails on manual selection and on both blocked-copy cases; on 1.2.1 all seven checks pass (`reports/ui/copy_check_1.2.0.json`, `copy_check_1.2.1.json`).
- **Screen-reader labels:** the accessibility tree announces the same labels before and after.
- **Download .txt** was already clean, and still is.
- **Not verified:** inside the real Hugging Face iframe, or in Firefox or Safari.

## 1.2.0, detection model v1.2 (2026-12-09)

**v1.2 has no test-set numbers.** It was developed and measured on dev only. An accuracy claim for it needs a new evaluation set (launch plan task 3.8).

**What changed:** one rule was added to the hybrid, on the server and in the in-browser demo (E-015, `docs/EXPERIMENTS.md`). It comes from the owner's real-browser check of the public demo with the synthetic test note.

| Problem in v1.1 (in-browser demo) | Cause | v1.2 rule |
|---|---|---|
| "rubina.qureshi68@example.com" became `[EMAIL_1].[EMAIL_2]`, with the "." visible | The int8 model split the address at its last "."; the server joins it through regex rule B, but the browser has no regex rules | **F punctuation merge:** two spans of the same type separated only by `.` `-` `/` `@`, with no whitespace, become one span |

No pair of gold spans in train or dev would be merged by rule F.

**Dev results** (600 documents; clean commit `7106f25`, reports in `reports/eval/v1.2/`, identical to the preview):

| Dev | v1.1 | v1.2 |
|---|---|---|
| Server hybrid: strict F1, missed PII characters (of 105,050) | 0.9961, 7 | 0.9961, 7 (unchanged) |
| In-browser fp32: strict F1, missed characters | 0.9950, 12 | **0.9961, 7** (same as the server) |
| In-browser demo (int8): strict F1, missed characters | 0.9927, 18 | **0.9938, 13** |

**Still open:** the Urdu-script name is labelled CNIC by the in-browser model, and "Bilal" in the Roman-Urdu line is missed (idea R14, task 4.5).

## 1.1.0, detection model v1.1 (2026-12-06)

**v1.1 has no test-set numbers.** The test sets were used once, for v1.0 at Milestone 8, and are spent. v1.1 was developed and measured on dev only, so the test-ID and test-OOD results below v1.0 do not apply to v1.1. An accuracy claim for v1.1 needs a new evaluation set (launch plan task 3.8).

**What changed:** two rules were added to the hybrid, on the server and in the in-browser demo (E-013, `docs/EXPERIMENTS.md`). The server's other systems ("RoBERTa only", "Regex rules") are unchanged from v1.0. Both fixes come from the owner's synthetic test note (`tests/fixtures/owner_test_note_2026-12-06.txt`), where v1.0 produced the outputs shown below.

| Bug in v1.0 (owner's note) | Cause | v1.1 rule |
|---|---|---|
| "Rubina ji" became `[PATIENT_4]i` | The tokenizer splits "ji" into "j" + "i", and the model labelled only "j" | **D word snap:** a span edge inside a word moves to the edge of the word |
| "Mayo Hospital Lahore" became `[HOSPITAL_3][ADDRESS_4]` | Not whitespace inside a span: "Lahore" split into "Lah" (labelled HOSPITAL) and "ore" (labelled ADDRESS) | **D:** both spans now cover "Lahore", and the longer one wins: `[HOSPITAL_3]` |
| "V4-V6" became `[ID_3]-[ID_4]6` | "V6" split into "V" + "6", and ECG leads were tagged as ID | **D**, then **E code filter:** ID spans shaped like ECG leads or ICD-10 codes are dropped |
| "ICD-10 E11.9" became `[ID_2]` | The model had never seen a clinical code: train and dev contain none | **E** |

**Dev results** (600 documents, same evaluator; the hybrid on the server's ONNX fp32 backbone gives the same numbers as PyTorch):

| Dev | v1.0 | v1.1 |
|---|---|---|
| Strict F1 | 0.9942 (6,811 correct, 55 false, 24 missed) | **0.9961** (6,817 correct, 36 false, 18 missed) |
| Missed PII characters (of 105,050) | 8 | 7 |
| In-browser demo (int8): strict F1, missed characters | 0.9918, 22 | 0.9927, 18 |

- **All of the dev change comes from rule D.** Rule E changes nothing on dev, because dev has no clinical codes. Its only evidence is the owner's note and the regression tests.
- **No gold span in train or dev starts or ends inside a word**, so rule D cannot cut a correct gold boundary. Rule D only moves an edge between two letters or digits, so it never adds or removes punctuation. Tests cover `Qureshi,`, `(0300 5561239)`, `Ayesha K.`, `LAB/24/00917` and an email followed by a full stop.
- **Rule E and the rule-cue rule (CLAUDE.md rule 3).** The filter's pattern contains the literal "ICD", which occurs in neither train nor dev. This is allowed, for four reasons:
  - Rule 3 governs cues that *detect* personal identifiers (`detectors/cues.py`, checked by `tests/test_cues.py`). Its purpose is to stop test-template wording from fitting the detectors to the test sets.
  - Rule E only *removes* spans.
  - "ICD" is part of the code's own text, not surrounding context.
  - It came from the owner's note, not from test data, and the test sets are spent.
- **Not fixed in v1.1, also seen in the owner's note:**
  - "Bilal" in the Roman-Urdu line and the Urdu-script name are not detected (task 4.5, idea R14);
  - numbered labels follow the exact text, so one person written three ways gets three numbers (`docs/REDACTION.md`; linking partial names is idea R3);
  - the shared boundary trim drops the full stop of a final initial ("Ayesha K." becomes "Ayesha K", against the annotation guide). This has been so since v1.0. Nothing leaks, since the full stop is not PII, and dev has no such name, so it is invisible there. Logged as idea R15.
- **Later:** putting clinical codes into the generator as text that is not PII, then retraining, is idea R13.

**Reproducing v1.0:** pass `--param word_snap=0 --param code_filter=0` to `privymed-eval`. `privymed-final` pins both rules off, so its configuration stays the Milestone 8 one.

## 1.0.0, detection model v1.0 (2026-12-06)

**Detection model v1.0 is the set of systems evaluated once at Milestone 8** (E-012, `docs/EXPERIMENTS.md`; results and limits in `docs/REPORT.md`):

| System | What it is |
|---|---|
| Regex | Hand-written patterns; every cue occurs in train or dev text |
| Presidio | Microsoft Presidio with the project's recognisers |
| RoBERTa | Fine-tuned `roberta-base`, checkpoint `roberta_s7` |
| DeBERTa | Fine-tuned `deberta-v3-base`, checkpoint `deberta_s42` |
| Qwen LLM | Qwen 3.5 4B (local, Ollama), prompt v2 |
| Hybrid | `roberta_s7` plus rules A (standalone-letter name filter), B (regex snap) and C (regex additions) |

Pre-registered in `configs/selected_models.yaml` before any test data was read.

**What each build runs:**

- **Server app (default system: hybrid).** RoBERTa runs on ONNX Runtime fp32. On all 600 dev documents its output is identical to the PyTorch hybrid that was evaluated at Milestone 8 (E-010). "RoBERTa only" and "Regex rules" are also offered.
- **In-browser demo (static Space).** RoBERTa **int8** with rule A only. This variant was **not** part of the Milestone 8 evaluation; it was measured on dev only (E-011). The footer says "in-browser int8 variant".

**Limits that apply to v1.0:**

- All data is synthetic. Test-ID shares its formats with training data; test-OOD shows how much every system drops on unseen formats.
- Known errors to be fixed in model v1.1 (launch plan task 1.4):
  - spans that end inside a word;
  - spans that include whitespace;
  - clinical codes (ICD-10, ECG leads) redacted as IDs;
  - one person can receive several numbered labels.

**Application in 1.0.0:**

- Redaction in mask, label and surrogate modes, with in-session review and correction.
- Institute accounts: five roles, policies, audit log and admin log.
- Synthetic dataset catalog.
- Institute dataset library. Uploads are off in hospital deployments, and the Dockerfile sets `PRIVYMED_UPLOADS=0`.
- Public landing page.

Details are in `CHANGELOG.md`.

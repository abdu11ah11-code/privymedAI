# Test-OOD (Milestone 2b)

Test-ID measures generalisation to unseen *document structures* in formats the systems have seen (ADR-003). **Test-OOD** measures what happens with **unseen document styles and unseen value formats**. It is written by a different process (a local LLM) and checked by a human.

## Why the labels come from "planted values"

If the evaluated detectors pre-labelled the notes and a human corrected them, the human would be anchored to the detectors. PII that every detector misses would then tend to be missing from the gold too, and every system would look better than it is.

So the gold starts from a process that does not involve any detector (`src/privymed/data_generation/ood.py`):

1. **Values first.** The entity factory draws the fictional values first: names, dates, phones, CNICs, IDs, emails, addresses and hospitals.
   - About half are in **formats the v1 generator never produces**, checked by a character-shape test against v1 values. Examples: "3rd of January, 2024", "0092-308-2996765", "92-300-1234567", "2024/ABC/12345", "KHAN Ayesha", "Ayesha K.", "Lahore, Model Town, Street 4, House 12" and upper-case hospital names.
   - Hospital names come from the test-only pool.
   - A cast is redrawn if two people would share a name word, or one value would sit inside another; either would make a gold label ambiguous.
2. **The note is written around them.** Qwen 3.5 4B, running locally through Ollama, writes a note in one of **18 styles absent from the v1 template families**, embedding each value verbatim. The styles are:
   - telemedicine transcript, WhatsApp chat, operation note, ambulance report, ED triage;
   - mortality review, medico-legal report, psychiatric assessment;
   - patient complaint letter, pharmacy log, vaccination card, physiotherapy diary;
   - voice-memo dictation, Roman-Urdu handover;
   - fitness certificate, consent record, labour record, home-visit log.
3. **Gold = the planted values.** The gold spans are the exact whole-token occurrences of the planted values. A note missing any value is regenerated, up to 4 attempts, or dropped.
4. **The owner reviews every note** (below). Qwen sometimes adds PII it was told not to add, and occasionally the gold boundary is incomplete; both are caught in review.

All evaluated configurations were pre-registered (`configs/selected_models.yaml`) before test-OOD was generated, and no system is tuned on it. Only counts from the drafts and flags are reported before Milestone 8.

## How flags are produced

`uv run privymed-review flags` proposes candidates for the reviewer from four sources:

- **Every evaluated system:** regex, Presidio, RoBERTa (ONNX), DeBERTa, the Qwen LLM (prompt v2) and the hybrid. Using all of them means no system's discoveries are favoured over another's (review M2b-I1).
- **Detector-independent patterns:** email, date (including month–year), CNIC, phone, ID (with medical codes such as "ICD-10" excluded), titled names, hospital names, addresses.
- **Words of planted names used elsewhere**, for example "Mrs. Khan".
- **Extension checks** for possibly truncated gold: a day before a date, a year after it, a surname after a name.

Two kinds of flag:

- **add:** candidate PII that overlaps no labelled span;
- **boundary:** a candidate that extends or straddles a labelled span. Accepting it replaces that span.

Candidates with different labels are never merged.

## Current draft (prompt ood-gen-v1.1)

Generated at clean commit `9336ae1` (`reports/data/ood_v1_generation.json`):

- **Notes:** 201 of 216 requested were kept, after 317 attempts (110 retries for a missing value, 6 for format); 15 were dropped.
- **Gold spans:** 2,451 planted, of which 1,210 (49%) are in OOD formats.
- **Styles:** 17 styles have 11–12 notes each. **Voice memo has 1**: the revised prompt did not fix it, so it stays a documented coverage gap.

`privymed-review flags` produced **1,013 flags**, about 5 per note: 773 *add* and 240 *boundary*. Proposal sources (one flag can have several):

| Source | Flags |
|---|---:|
| Presidio | 597 |
| RoBERTa | 341 |
| hybrid | 337 |
| DeBERTa | 238 |
| patterns | 193 |
| LLM | 189 |
| regex | 166 |
| planted name words | 76 |
| extension checks | 64 |

Presidio is the noisiest proposer (its dev precision is the lowest of the six), so many of its flags are quick dismissals.

**The reviewer never sees a flag's source.** The review UI shows each flag's text, suggested label and kind (add or boundary), never which system or pattern proposed it. Otherwise the reviewer could defer to a system they trust. The sources are saved with every decision (`flag_sources` in the review record) and used only in the report and the Milestone 8 sensitivity analysis.

## Who reviews (protocol v3, decided 2026-12-04)

The owner could not do the full review, so it is done by **Claude (Anthropic)**, and the owner checks a sample. Every test-OOD result carries this wording: **"Gold labels reviewed by Claude (Anthropic) under the documented protocol; a random sample of 20 notes checked by the owner, agreement X%"**, where X is the strict F1 from `reports/data/ood_v1_review.json`.

- **The full review (201 notes) is by Claude.** It runs through `scripts/ood_claude_review.py`, which shows each note exactly as the review UI does: planted spans, and flags without their source. Decisions are saved through the same store and validation, and each record says `reviewer: claude` with the model id. The annotation rules are unchanged.
- **The owner's audit:** the owner labels the 20 stratified blind-sample notes from scratch in the review UI. The blind screen receives the note text only: no planted values, no flags and no reviewed labels.
- **Independence:**
  - The owner's audit labels are never shown to the reviewer; under earlier protocols they became flags, and now they don't.
  - Disagreements are reported, not fed into the gold.
  - So the agreement figure is a genuine check of the reviewed gold by a second, independent annotator.
- **Why the reviewer may read test notes now:** the rule against reading test notes protects the systems from being tuned on test data. The systems are frozen and fingerprinted from the first saved review decision (below), so nothing read during the review can change what is scored. Claude is not one of the evaluated systems; the evaluated LLM is Qwen 3.5 4B.
- **Limits of this design:**
  - An AI reviewer may share blind spots with the AI-written notes or with the detectors.
  - The owner's sample (20 notes) measures agreement, not the error of the remaining 181 notes.
  - The Milestone 8 sensitivity analysis (planted-only vs. final gold) shows how much the review changed the results.

### Reviewer conventions (applied in the v3 review)

`docs/ANNOTATION_GUIDE.md` is the rule book. Where it left a case open, the review applied these choices consistently across all 201 notes. They are recorded here so the owner's audit and later readers can see them; the owner may disagree with any of them, and the audit reports such disagreements.

- **Names**
  - Named people who are not staff (relatives, the "brother" given a name, a named cousin) → `PATIENT`. Planted spans that the generator labelled `STAFF` for such people were relabelled.
  - Surname or first name alone ("Mr. Bell", "Dr. Lodhi", "Nurse Sarah", "Dr. W.") → `PATIENT` or `STAFF` by role. Misspelt repeats of a planted name ("Rabia Gillian") count as the name.
  - Excluded from the span: titles (Dr., Mr., Nurse), credentials (MD, RN), roles and a possessive `'s`. A trailing initial keeps its full stop ("MAHNOOR M.").
  - When the role is unclear, the label follows the sentence ("Mr. Powell appeared agitated during the screening" → `PATIENT`).
- **Dates**
  - Every calendar date → `DATE`, including dates not about the patient (expiry dates, report dates) and written-out forms ("October fourth", "January 15th").
  - Month with year ("June 2026", "Dec-2019", "06/2023") → `DATE`. Day of month alone ("on 15th") → `DATE`.
  - Not dates: bare years, "early 2024", seasons, weekdays, relative expressions ("yesterday", "next week"), times of day, durations and ages. Surrounding words ("the", "of", "approximately") stay outside the span.
- **Identifiers (`ID`)**
  - Case, incident, police-file, log-entry and prescription numbers → `ID`, without a leading `#`, `No.` or `ID#`. A partial card number ("ending in 9842") → `ID`.
  - Not identifiers: vaccine batch and lot numbers, room and bed numbers, ambulance unit numbers, doses and vital-sign readings.
- **Places**
  - A street, an intersection or a sector smaller than a city → `ADDRESS`. A city or region alone → not labelled.
  - Facility names not planted by the generator ("Regional Trauma Centre", "Highgate Heart Institute", a clinic website domain) → `HOSPITAL`. Generic words ("the hospital", "facility", "Patient Relations Office", department names) → not labelled.
- **Text noise:** speaker labels such as "Patient:" and "Doctor:", chat timestamps, Roman-Urdu filler words, drug names and medical abbreviations (SpO2, NPO, ECG, MI) were dismissed.

## How to review (owner)

```powershell
uv run privymed-review serve   # opens the review UI on http://127.0.0.1:8765
```

1. **Blind pass (20 notes) first.** Nothing is pre-marked. Select every piece of PII with the mouse and press its number key (1 = PATIENT … 9 = HOSPITAL). Work as you would on a real note.
   - **How the 20 are chosen:** stratified by style, with seed `BLIND_SEED = 4242` (`ood_review.blind_ids`). The styles are visited in a seeded random order, one note per style per round, and each note is a seeded random choice within its style. With 18 styles, every style gets one note and two styles get a second; the single voice-memo note is therefore always in the blind pass. `freeze` writes the seed, the method, the chosen ids and the per-style counts to the manifest.
2. **Full review (every note).**
   - Coloured text shows labelled spans. A red dashed underline marks an open flag, and all open flags are also listed on the right.
   - Click a flag, or its line in the list, then press **A** to accept it with its suggested label, a number to accept it with another label, or **X** to dismiss it. Every flag must be decided before saving; the server enforces this.
   - To add PII nobody flagged, select it and press its number key. Labelling over an open flag resolves it.
   - To fix a label, click the span and press a number. To remove it, click it and press **Delete**.
   - **Enter** saves and moves to the next note. Use **Reject note…** only if a note is unusable, and give a reason.
   - For the 20 blind-pass notes, any span you marked in the blind pass that differs from the planted labels appears as a flag. Like every flag, it is not marked with its source, so you decide it on its merits; this is the adjudication.
3. **Breaks are fine.** Progress is saved after every note; stop with Ctrl+C and resume later.
4. **Back up your work regularly.** Your review is human work that cannot be regenerated:
   ```powershell
   uv run privymed-review backup --to "$env:USERPROFILE\OneDrive\privymed-backups"
   ```
5. **Rules:** see the "Annotation rules" box in the UI and `docs/ANNOTATION_GUIDE.md`.
   - Titles are not part of names.
   - The full stop of an initial is ("Ayesha K.").
   - Roles ("the nurse") are not PII.
   - Times and durations are not dates.

**Effort (an estimate, not measured):** about 2–3 hours with ~5 flags per note, assuming around 30–45 s per note and about 1 min per blind note. The UI records the actual time per note, and the review report sums it.

**Under protocol v3** the owner's part is only step 1, the blind audit of 20 notes (about 20 minutes, also an estimate). It can come before or after Claude's review. Steps 2–4 describe the full review, now done by Claude.

## Frozen systems, from review start to final results

From the first saved review decision until the Milestone 8 results are published, **no evaluated system changes**. That covers:
- regex rules and cues, Presidio settings and the LLM prompt;
- the transformer checkpoints, the ONNX export and the hybrid rules;
- `configs/selected_models.yaml`.

The flags were produced by these systems, and the reviewer's decisions are measured against them. A change during review would mean the gold was shaped by different systems from the ones scored. A system that has to change after this point is reported as a new, post-hoc system, never in place of the pre-registered one.

This is checked, not just promised:
- The first saved decision writes `data/synthetic/ood_v1/review_start.json`, with a SHA-256 fingerprint of the systems (`ood_review.systems_fingerprint`). The fingerprint covers `configs/selected_models.yaml`, the Python code under `src/privymed/detectors`, `hybrid`, `llm` and `onnx`, every checkpoint the pre-registration names, and `models/onnx`.
- `freeze` refuses if the fingerprint has changed, and writes it to the manifest.
- The Milestone 8 run must refuse if the fingerprint differs from the manifest (docs/EVALUATION.md).
- Not covered by the fingerprint: the Qwen model weights served by Ollama. The model tag and digest are recorded in the generation record; keep the same pull until Milestone 8.

## Freezing

```powershell
uv run privymed-review freeze
```

`freeze` refuses to run if:

- any note or blind note is unfinished;
- a review record was made on a different draft (checked by SHA-256);
- flag decisions don't match the current flags;
- the working tree is dirty;
- test-OOD is already frozen (unless `--force` is given).

It then writes:

- `data/synthetic/ood_v1/test_ood.jsonl`, the frozen test set (git-ignored, like all generated data);
- two more gold versions of the same notes, for the pre-registered sensitivity analysis:
  - `test_ood_planted.jsonl`: the planted values only, as generated;
  - `test_ood_planted_adds.jsonl`: the planted values plus the spans added in review that overlap no planted span (no removals and no boundary changes).

  Both are listed in the manifest, so the evaluator's test guard protects them like the test set;
- `data/manifests/ood_v1.json`, which holds the SHA-256 of the test file, the drafts, the review and the flags. The evaluator's test guard refuses test-OOD and the drafts without `--final` (Milestone 8). A draft manifest (`ood_v1_draft.json`) guards the drafts from the moment they are generated;
- `reports/data/ood_v1_review.json`, with counts only:
  - planted spans kept or removed, and spans added in review;
  - flag decisions per source and kind;
  - the blind-pass figures described below.

### What the blind pass (owner audit) does and does not measure

Under protocol v3 the blind pass is the **owner's independent audit** of the gold reviewed by Claude. The owner never sees the reviewed labels, and the reviewer never sees the owner's. Earlier protocols had one person do both, so the blind pass could not measure the gold's error. Now it measures agreement between two independent annotators on 20 notes. It still cannot measure the error of notes outside the sample, or errors both annotators share. It reports:

- agreement between the fresh pass and the final gold (strict P/R/F1, and gold characters found);
- how many spans the fresh pass found that neither the planted values nor any flag proposed, and how many of those were kept. A high number would mean the proposal pipeline misses PII;
- blind spans that have no overlap in the final gold (disagreements; under v3 they are reported, not adjudicated into the gold).

## Dropped notes

The generator kept 201 of 216 notes. The breakdown comes from `scripts/ood_dropped_breakdown.py`, written to `reports/data/ood_v1_dropped.json`:
- **How it works:** the script recomputes every note's planted values from its seed, without the LLM, and checks the kept notes' counts against the draft.
- **What it reads:** only ids and metadata, never note text.

| Style | Requested | Kept | Dropped |
|---|---:|---:|---:|
| voice memo | 12 | 1 | 11 |
| ambulance report | 12 | 11 | 1 |
| psychiatric assessment | 12 | 11 | 1 |
| telemedicine transcript | 12 | 11 | 1 |
| WhatsApp chat | 12 | 11 | 1 |
| the other 13 styles | 12 each | 12 each | 0 |

**By value format:**
- The 15 dropped notes were asked to contain 122 values. 61 (50.0%) were in formats new to test-OOD and 61 in v1 formats.
- The kept notes were asked to contain 1,513 values, of which 753 (49.8%) were in new formats.
- So the drops are **not** concentrated in new-format values: 11 of the 15 come from one style. Per entity type, the dropped values were:

| Type | Values asked for | In a new format |
|---|---:|---:|
| ADDRESS | 7 | 3 |
| CNIC | 8 | 5 |
| DATE | 32 | 17 |
| EMAIL | 6 | 1 |
| HOSPITAL | 11 | 4 |
| ID | 12 | 7 |
| PATIENT | 15 | 6 |
| PHONE | 9 | 6 |
| STAFF | 22 | 12 |

**NOT RECOVERABLE:** which value made each note fail. The generator logged only totals: 110 retries for a missing value and 6 for format.

## Voice memo: reporting rule (pre-registered)

Only 1 voice-memo note survived generation. The rule, fixed before the review:
- That note counts in every overall test-OOD score, like any other note.
- Per-style results are reported only for styles with **at least 5 notes in the frozen set**. Voice memo, and any style that falls below 5 after rejections, appears as "n = 1, not reported" (or the actual n), never with a score.
- No claim is made about dictated or all-lowercase text. It stays a documented coverage gap (IDEAS R11, R12).
- No note is regenerated or added after the review starts.

## Generation history (disclosed)

- **First draft (prompt ood-gen-v1, commit `4f023ec`): discarded unreviewed.** It had 199 notes, 2,424 planted spans and 315 flags (`reports/data/ood_v1_generation.json` at commit `2e6b376`).
- **Why it was discarded:** the independent review of the tooling found problems in both the generator and the review method:
  - some "new" formats were near-duplicates of v1 formats;
  - people could share a name word, making labels ambiguous;
  - flags came only from two of the evaluated systems;
  - boundary errors in the planted gold could not be surfaced;
  - the voice-memo prompt failed for 11 of 12 notes.
- **Nobody had reviewed or read the first draft.** Regenerating with the fixed generator (prompt ood-gen-v1.1) cost machine time only. The current figures are in `reports/data/ood_v1_generation.json`.
- **NOT VERIFIED (a statement of practice, not checkable from the repository):** before the review, the developer did not read test-set notes. Generation QA used a separate seed (999), and only counts were inspected.
- **From 2026-12-04 the test-OOD notes are read by Claude (the developer) as the reviewer** (protocol v3). This happens only after the evaluated systems were frozen and fingerprinted, so it cannot influence what is scored. The test-ID notes remain unread.

## Known limitations

- **One 4B model writes every note,** so the styles are "LLM-flavoured" rather than real clinical writing.
- **The generator is the same model as an evaluated system.** Qwen 3.5 4B also runs as the LLM baseline (prompt v2), so it may find text it wrote itself easier (self-familiarity). Results for the LLM baseline on test-OOD must be read with this in mind. A second generator model is a planned extension (`plans/IDEAS.md`).
- **Name pools are shared with train** (finite pools; ADR-007). Name *formats* and document styles are new.
- **The reviewer decides each proposal,** even though the proposals come from all evaluated systems; system outputs are never accepted automatically. PII that no system, no pattern and no reviewer notices cannot be in the gold. The blind pass gives a partial view of this.
- **The reviewer is an AI model** (Claude, protocol v3), checked by the owner on a 20-note sample. It is a different model family from the evaluated LLM and from the note writer (both Qwen). It can still share blind spots with AI-written text, and the gold is described as such wherever test-OOD results appear.
- **The drafts and the review exist only locally** (git-ignored) and cannot be regenerated exactly: LLM output, and human judgement. Only their hashes are committed, so keep backups.

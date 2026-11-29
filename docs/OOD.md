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

## How to review (owner)

```powershell
uv run privymed-review serve   # opens the review UI on http://127.0.0.1:8765
```

1. **Blind pass (20 notes) first.** Nothing is pre-marked. Select every piece of PII with the mouse and press its number key (1 = PATIENT … 9 = HOSPITAL). Work as you would on a real note.
2. **Full review (every note).**
   - Coloured text shows labelled spans. A red dashed underline marks an open flag, and all open flags are also listed on the right.
   - Click a flag, or its line in the list, then press **A** to accept it with its suggested label, a number to accept it with another label, or **X** to dismiss it. Every flag must be decided before saving; the server enforces this.
   - To add PII nobody flagged, select it and press its number key. Labelling over an open flag resolves it.
   - To fix a label, click the span and press a number. To remove it, click it and press **Delete**.
   - **Enter** saves and moves to the next note. Use **Reject note…** only if a note is unusable, and give a reason.
   - For the 20 blind-pass notes, any span you marked in the blind pass that differs from the planted labels appears as a flag ("blind pass"). Decide each one; this is the adjudication.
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
- `data/manifests/ood_v1.json`, which holds the SHA-256 of the test file, the drafts, the review and the flags. The evaluator's test guard refuses test-OOD and the drafts without `--final` (Milestone 8). A draft manifest (`ood_v1_draft.json`) guards the drafts from the moment they are generated;
- `reports/data/ood_v1_review.json`, with counts only:
  - planted spans kept or removed, and spans added in review;
  - flag decisions per source and kind;
  - the blind-pass figures described below.

### What the blind pass does and does not measure

Both passes are by the **same reviewer**, and the final gold includes the reviewer's adjudication of their own blind spans. So the blind pass is **not** an independent inter-annotator agreement and cannot measure the final gold's own error. It reports:

- agreement between the fresh pass and the final gold (strict P/R/F1, and gold characters found);
- how many spans the fresh pass found that neither the planted values nor any flag proposed, and how many of those were kept. A high number would mean the proposal pipeline misses PII;
- blind spans that have no overlap in the final gold (rejected in adjudication).

## Generation history (disclosed)

- **First draft (prompt ood-gen-v1, commit `4f023ec`): discarded unreviewed.** It had 199 notes, 2,424 planted spans and 315 flags (`reports/data/ood_v1_generation.json` at commit `2e6b376`).
- **Why it was discarded:** the independent review of the tooling found problems in both the generator and the review method:
  - some "new" formats were near-duplicates of v1 formats;
  - people could share a name word, making labels ambiguous;
  - flags came only from two of the evaluated systems;
  - boundary errors in the planted gold could not be surfaced;
  - the voice-memo prompt failed for 11 of 12 notes.
- **Nobody had reviewed or read the first draft.** Regenerating with the fixed generator (prompt ood-gen-v1.1) cost machine time only. The current figures are in `reports/data/ood_v1_generation.json`.
- **NOT VERIFIED (a statement of practice, not checkable from the repository):** the developer did not read test-set notes. Generation QA used a separate seed (999), and only counts were inspected.

## Known limitations

- **One 4B model writes every note,** so the styles are "LLM-flavoured" rather than real clinical writing.
- **The generator is the same model as an evaluated system.** Qwen 3.5 4B also runs as the LLM baseline (prompt v2), so it may find text it wrote itself easier (self-familiarity). Results for the LLM baseline on test-OOD must be read with this in mind. A second generator model is a planned extension (`plans/IDEAS.md`).
- **Name pools are shared with train** (finite pools; ADR-007). Name *formats* and document styles are new.
- **The reviewer decides each proposal,** even though the proposals come from all evaluated systems; system outputs are never accepted automatically. PII that no system, no pattern and no reviewer notices cannot be in the gold. The blind pass gives a partial view of this.
- **The drafts and the review exist only locally** (git-ignored) and cannot be regenerated exactly: LLM output, and human judgement. Only their hashes are committed, so keep backups.

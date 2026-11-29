# Test-OOD (Milestone 2b)

Test-ID measures generalisation to unseen *document structures* in formats the systems have seen (ADR-003). **Test-OOD** measures what happens with **unseen document styles and unseen value formats**. It is written by a different process (a local LLM) and checked by a human.

## Why the labels come from "planted values"

If the evaluated detectors pre-labelled the notes and a human corrected them, the human would be anchored to the detectors. PII that every detector misses would then tend to be missing from the gold too, and every system would look better than it is.

So the gold starts from a process that does not involve any detector (`src/privymed/data_generation/ood.py`):

1. **Values first.** The entity factory draws the fictional values first: names, dates, phones, CNICs, IDs, emails, addresses and hospitals.
   - About half are in **formats the v1 generator never produces**, for example "3rd of January, 2024", "0092-308-2996765", "UHID483920117" and "NAWAZ Abdullah".
   - Hospital names come from the test-only pool.
2. **The note is written around them.** Qwen 3.5 4B, running locally through Ollama, writes a note in one of **18 styles absent from the v1 template families**, embedding each value verbatim. The styles are:
   - telemedicine transcript, WhatsApp chat, operation note, ambulance report, ED triage;
   - mortality review, medico-legal report, psychiatric assessment;
   - patient complaint letter, pharmacy log, vaccination card, physiotherapy diary;
   - voice-memo dictation, Roman-Urdu handover;
   - fitness certificate, consent record, labour record, home-visit log.
3. **Gold = the planted values.** The gold spans are the exact whole-token occurrences of the planted values. A note missing any value is regenerated, up to 4 attempts, or dropped.
4. **The owner reviews every note.** Qwen sometimes adds PII it was told not to add, for example a bare first name or an extra date. Those are caught in review.

All evaluated configurations were pre-registered (`configs/selected_models.yaml`) before test-OOD was generated, and no system is tuned on it. Generation QA used a separate seed, so the developer did not read test-set notes.

## Generation result (draft, before review)

The figures come from `reports/data/ood_v1_generation.json`, a copy of the generator's record. They were produced with `uv run privymed-ood` at commit `4f023ec`; `ood.py` was unchanged from the launch of the run to that commit.

- **Notes:** 199 of 216 requested were kept, after 336 generation attempts (129 retries because a planted value was missing, 8 because of bad formatting). 17 notes were dropped.
- **Gold spans:** 2,424 planted gold spans, of which 1,011 (42%) are in OOD formats.
- **Styles:** every style has 10–12 notes **except voice memo (1 of 12)**. The instruction "all lowercase" conflicts with "copy the values exactly", so Qwen changes the values' case. This is documented as a coverage gap, not patched after generation.
- **Flags:** 315 for review (`privymed-review flags`), each with one or more reasons:
  - 118 from patterns;
  - 53 from words of planted names;
  - 138 from regex proposals;
  - 225 from hybrid proposals.

## How to review (owner)

```powershell
uv run privymed-review flags   # once, after generation: candidate spans
uv run privymed-review serve   # opens the review UI on http://127.0.0.1:8765
```

1. **Blind sample (20 notes) first.** Nothing is pre-marked. Select every piece of PII with the mouse and press its number key (1 = PATIENT … 9 = HOSPITAL). Work as you would on a real note. This measures how much a careful reviewer misses.
2. **Full review (every note).**
   - Solid highlights are the planted labels; check them.
   - Dashed red boxes are *flagged candidates*. Press **A** to accept one (with the suggested label, or press a number to choose another) or **X** to dismiss it. Every flag must be decided before saving.
   - To add PII nobody flagged, select it and press its number key.
   - To fix a label, click the span and press a number. To remove a span, click it and press **Delete**.
   - **Enter** saves and moves to the next note. Use **Reject note…** only if a note is unusable (unrealistic, broken), and give a reason.
3. **Breaks are fine.** Progress is saved after every note; stop the server with Ctrl+C and resume later.
4. **Rules:** see the "Annotation rules" box in the UI, and `docs/ANNOTATION_GUIDE.md`.
   - Titles are not part of names.
   - Roles ("the nurse") are not PII.
   - Times and durations are not dates.

Expected effort is about 1–2 hours: roughly 20 s per note, plus about 1 min per blind note.

## Freezing

```powershell
uv run privymed-review freeze
```

This refuses to run until every note is reviewed and the blind sample is done. It then writes:

- `data/synthetic/ood_v1/test_ood.jsonl`, the frozen test set (git-ignored, like all generated data);
- `data/manifests/ood_v1.json`, the SHA-256 manifest. Its presence makes `privymed-eval` refuse test-OOD without `--final` (Milestone 8);
- `reports/data/ood_v1_review.json`, with counts only:
  - planted spans kept or removed;
  - spans added in review;
  - flags accepted per source;
  - blind-sample agreement (strict P/R/F1 and gold characters found).

## Known limitations

- The notes are written by one 4B model, so the styles are "LLM-flavoured" rather than real clinical writing.
- Name pools are shared with train (finite pools; ADR-007). Name *formats* and document styles are new.
- Flags include proposals from two evaluated systems (regex, hybrid). The reviewer decides each one, and the blind sample quantifies the residual anchoring risk.

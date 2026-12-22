# Redaction engine (Milestone 7)

Detection finds spans; redaction turns them into safe text. Code: `src/privymed/redaction/`
(`engine.py`, `surrogates.py`, `cli.py`). Tests: `tests/test_redaction.py`. Dev check:
`scripts/redaction_check.py` → `reports/analysis/redaction_dev.json`.

## Modes

| Mode | `Pt Ayesha Khan, 0300-1234567` becomes | Keeps | Reveals |
|---|---|---|---|
| `mask` | `Pt ███████████, ████████████` | length, line breaks, every offset | each entity's length |
| `label` | `Pt [PATIENT], [PHONE]` (`indexed=True`: `[PATIENT_1]`) | entity types; with indexing, which mentions are the same value | types and count of entities |
| `surrogate` | `Pt Kimberly Hill, 0919-0748337` (example, seed-dependent) | readability, formats, date intervals | that something was there is hidden; formats and intervals are real |

**Limit of numbered labels:** numbers follow the exact text of a mention, not the person. One person written three ways gets three numbers: in the owner's note, "Rubina Akhtar Qureshi", "Qureshi" and "Rubina ji" became `[PATIENT_1]`, `[PATIENT_2]` and `[PATIENT_4]`, and "Kamran Siddiqui", "K. Siddiqui" and "Siddiqui" three STAFF numbers. Do not read different numbers as different people. Linking partial names is idea R3 (`plans/IDEAS.md`).

## Guarantees (property-tested with `hypothesis`)

- Every character outside the spans is copied unchanged and in order (byte-for-byte for
  UTF-8 files: the CLI reads and writes bytes and never translates line endings).
- `mask`: every character of a span except line breaks becomes `█`.
- `label`: a span becomes `[TYPE]` / `[TYPE_n]`.
- `surrogate`: a span becomes a fake value that differs from the original, or a label when
  no safe surrogate exists. It never falls back to the original.
- Overlapping predictions merge into their union. In surrogate mode, a merge of different
  types always becomes a label.

## Surrogate design

- **Consistent within a document, fresh across documents.** Names are mapped word by word
  ("Ayesha Khan" … "Khan, Ayesha" → "Kimberly Hill" … "Hill, Kimberly"). Numbers are mapped
  by digit string. Email local parts reuse name surrogates, and domains of one organisation
  share one fake domain.
- **v2 types.** GOV_ID, FINANCIAL, VEHICLE and DEVICE_ID keep their layout with new
  characters; LOCATION becomes another city; AGE, WEB, OCCUPATION, EMPLOYER and GROUP become a
  label.
- **Or consistent per patient.** With a patient secret (HMAC of the job key and the patient
  number, `redaction/patient.py`) every draw is seeded by the value it replaces, so all of a
  patient's documents share one date shift and one fake value per real value, in any order and
  on any worker, with no stored table. Used by `privymed-batch --patient-field`
  ([BATCH.md](BATCH.md), section 4a). City names may then repeat a real city of the note.
- **Unpredictable seed.** Without a seed, the generator takes 256 bits from `secrets` and the
  date shift comes from the OS generator. A small seed could be enumerated from one
  published surrogate, recovering the date shift. A text-derived seed would let anyone
  confirm a guessed original by re-running the redaction.
- **Date shifting.** One random offset per document, 30–365 days either way, so intervals
  and ages stay true. Numeric day/month order is decided once per document when its dates
  allow it. Unparseable dates (typos, "5th of March", weekday prefixes) become `[DATE]`.
- **Refuse rather than leak.** If a "name" contains digits, a phone contains letters, a
  merge mixes types, or no acceptable draw exists, the span becomes a label.
- **No real values.** No surrogate equals one of the document's real values or contains a
  distinctive word (3+ letters, not a title or generic place word) of a real name, hospital
  or address. Dates are the exception: the constant shift can map one date onto another
  real date, which reveals nothing beyond the shift.

## Dev check (gold spans, 600 documents)

Run `uv run python scripts/redaction_check.py`. It isolates redaction from detection by
redacting with gold spans. End-to-end leak with a detector equals the detection leak
(`docs/EVALUATION.md`) plus whatever this check finds. Results are in E-008
(`docs/EXPERIMENTS.md`).

## Known limitations

- **Linkage across mentions is lexical.** "Ayesha Khan" and "Khan" share the surname's
  surrogate. An email address processed *before* the name it contains does not reuse that
  name's surrogate. A lone first name ("Ayesha") is treated as a surname.
- **Surrogate origin is not preserved.** A Pakistani name may become an international one,
  and vice versa.
- **`mask` reveals lengths, and `label` reveals entity counts.** Choose the mode for the
  threat model.
- **The regex detector's name patterns are ASCII-only** (found while testing the CLI with
  "Zoë Núñez"). Dataset v1 has ASCII names only, so no benchmark covers this. This is a
  detector limitation, not a redaction one.
- **Research prototype for synthetic text.** Not a certified de-identification tool; no
  compliance claim is made.

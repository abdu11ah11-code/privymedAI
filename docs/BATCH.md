# Bulk redaction with `privymed-batch`

`privymed-batch` redacts large files: JSONL, CSV or Excel. It reads a file a chunk at a time, redacts it and writes the result. It can stop and resume, use several CPU processes or a GPU, and treat each table column differently.

Research prototype for **synthetic** text. Not a certified de-identification tool; no regulatory compliance is claimed. De-identification is not anonymisation: a person should review a sample of every job before anything leaves the institution.

## 1. Install

CPU (the default, same environment as the rest of PrivyMed):

```powershell
uv sync                       # once, while online
uv run --no-sync privymed-batch --help
```

Always use `uv run --no-sync`. A plain `uv run` checks the lock file online and fails without internet.

Excel support needs `openpyxl` (the `excel` group, installed by a plain `uv sync`).

GPU (optional, NVIDIA only):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_gpu_env.ps1     # once, while online
.venv-gpu\Scripts\privymed-batch --device cuda ...
```

The GPU build of ONNX Runtime cannot live in the same environment as the CPU build, so the script makes a separate `.venv-gpu` (onnxruntime-gpu 1.32.0 with the CUDA 13 and cuDNN 9 wheels, a large download). The web app never uses the GPU. If `--device cuda` cannot use CUDA, the job prints a warning and runs on the CPU.

**Model.** The default (`--system hybrid`) is detection model v2.0, the same 19-type model the web app uses. It needs `models/onnx/openmed_small_v2_s42`. If it is missing, the job stops before writing anything; fetch it with `scripts/fetch_model.py` ([DEPLOY.md](DEPLOY.md)). Until 2026-12-22 this tool still ran model v1.2 (9 types), so **files made with an earlier copy should be redacted again**: passport numbers, IBANs, places outside an address, castes and religions had no rule there.

## 2. Examples

JSONL, one object per line; the `text` field is redacted, every other field is copied:

```powershell
uv run --no-sync privymed-batch --input notes.jsonl --output notes.redacted.jsonl
uv run --no-sync privymed-batch --input notes.jsonl --output out.jsonl --text-field note,comment
```

CSV (UTF-8 with or without BOM, any line ending, line breaks inside quoted cells):

```powershell
uv run --no-sync privymed-batch --input table.csv --output table.redacted.csv
```

Excel (first sheet, first row is the header; the output must be `.xlsx`):

```powershell
uv run --no-sync privymed-batch --input table.xlsx --output table.redacted.xlsx
```

Large job on the GPU, 1 million rows:

```powershell
.venv-gpu\Scripts\privymed-batch --device cuda --batch 64 --chunk 2048 --input big.csv --output big.redacted.csv --columns clinical_note,nurse_comment
```

Useful options:

| Option | Meaning |
|---|---|
| `--mode label` | `[PATIENT]` (default). Also `mask`, `surrogate` (invented values) and `pseudonym` (section 4) |
| `--indexed` | label mode: `[PATIENT_1]`, `[PATIENT_2]` within one text |
| `--workers N` | N CPU processes, each with its own model; output keeps the input order. On the owner's 8-core laptop 2 workers were about as fast as 1 (section 7) |
| `--chunk N` | rows per step; a checkpoint is saved after each step (default 512) |
| `--batch N` | model windows per call (default 8) |
| `--max-batch-tokens N` | also cap the padded tokens per call, so long notes go in smaller batches (on the laptop GPU, 1024 was the best of the settings tried, section 7) |
| `--system hybrid_v1` | the older model v1.2, 9 types |
| `--system regex_v2` | the 19-type rules only, no model (fast, weaker on names). `regex` is the 9-type version |
| `--patient-field mrn` | one patient, one set of invented values and one date shift (section 4a) |
| `--shift-dates` | label and pseudonym mode: shift dates instead of hiding them (section 4a) |
| `--also-redact AGE,OCCUPATION,EMPLOYER` | hide these types too. They are detected but left visible by default (owner decision 2026-12-17). No other type can be switched off |

## 3. Tables: what happens to each column

For CSV and Excel each column gets one action:

- **text**: free text, sent to the detector (model and rules);
- **cell:LABEL**: an identifier column: the whole cell is replaced as that label (for example `cell:CNIC`), without the model;
- **keep**: copied unchanged (numbers, codes, flags).

By default the actions are **guessed** from the first 200 rows and the header:

1. a column whose cells average at least 5 words is **text**;
2. otherwise a header word such as name (also inside a word: `PatientName`, `fullname`), patient, father, mother, donor, doctor, CNIC, phone, mobile, email, MRN, passport, NICOP, IBAN, account, vehicle, address, village, district, city, religion, caste, date, DOB or hospital makes it **cell:** with the matching label (`patient_id` and `doctor_no` become `cell:ID`, `patient_phone` becomes `cell:PHONE`);
3. otherwise, if any sampled cell holds a word (two letters in a row, any script), the column is **text**, so the detector checks it: an unknown column is checked, not copied;
4. a column whose sampled cells are mostly full dates is **cell:DATE** even if its header does not say so ("visit", "seen_on");
5. only columns of numbers, one-letter flags and short codes ("C12.3") are **keep**.

The guess can still be wrong, in both directions: a header word can send a column to whole-cell redaction it did not need, and a column whose first 200 rows are numbers but later rows hold names is kept. **Check `column_policy` in the job report**, and set the policy yourself for real work:

```powershell
uv run --no-sync privymed-batch --input t.csv --output o.csv --columns note,remarks   # only these, as text
uv run --no-sync privymed-batch --input t.csv --output o.csv --column-policy policy.yaml
```

```yaml
# policy.yaml
columns:
  patient_name: cell:PATIENT
  father_name: cell:PATIENT
  cnic: cell:CNIC
  clinical_note: text
  ward_code: keep
default: keep        # columns not listed (leave out to guess them)
```

Hundreds of columns are fine: kept and whole-cell columns need no model.

## 4. Consistent pseudonyms and the key

`--mode pseudonym` replaces each value with a keyed code such as `[PATIENT_7f3a9c1e04b2d861]`. The same value (case and spacing ignored) gets the same code in every row, file and job that uses the **same key**, so researchers can link a patient's visits without seeing the name.

The code is the first 64 bits of HMAC-SHA256 of the label and value under the key (two different values sharing a code among a million is about a 3 in 100 million chance). Treat the key as a secret:

- give it in the environment, never on the command line: `$env:PRIVYMED_PSEUDONYM_KEY = '<at least 16 characters>'`, or `--key-file path\to\key.txt`;
- PrivyMed never writes the key to outputs, reports or logs;
- whoever has the key can test guesses ("is Amina Khan `[PATIENT_7f3a9c1e04b2d861]`?"): keep it with the data controller, not with the researchers;
- a new key gives new codes; losing the key means earlier codes can no longer be matched to new jobs.

Pseudonymised data is still personal data in most laws.

## 4a. One patient, one set of values, and date shifting

Name the column that holds the patient number and PrivyMed keeps each patient's records consistent:

```powershell
uv run --no-sync privymed-batch --input t.csv --output o.csv --mode surrogate --patient-field mrn
uv run --no-sync privymed-batch --input t.csv --output o.csv --mode pseudonym --patient-field mrn --shift-dates
```

- **`--mode surrogate`**: "Ayesha Khan" becomes the same invented name in every record of that patient, and another invented name for another patient.
- **Dates**: all dates of one patient, in notes and in date columns, move by the same secret number of days (30 to 365, either way). The days between two visits stay true; the real dates are gone. `--shift-dates` does this alone in label and pseudonym mode.
- **The patient column** always becomes a keyed code such as `[ID_7f3a9c1e04b2d861]`, whatever the column policy says, so records can still be grouped by patient.
- It needs the key of section 4. The same key and patient number give the same values in later files. Nothing is stored: values are computed from the key.

What to know before using it:

- Records with an empty patient number share nothing with other records, and in label and pseudonym mode their dates become `[DATE]`. The report counts them (`records_without_patient`).
- Patient numbers are compared without case and extra spaces only. `MRN-0042` and `MRN 42` count as two patients.
- **One real date gives away one patient's shift.** The job stops if it would copy a column that looks like dates next to shifted dates (it checks the first 200 records). A date the detector misses in a note has the same effect, so review a sample.
- `05/03/2024` can be 5 March or 3 May. By default this is decided per text, day first when unclear. If the whole file uses one order, say so with `--date-order dmy` or `mdy`; a date that does not fit is then hidden, not guessed.
- "March 2024" shifts to the nearest month, so intervals from such dates are approximate. Dates that cannot be read are hidden; the report counts them (`dates`).
- Weekdays and seasons change. Do not use shifted data for questions about them.
- An invented value is drawn again when it would repeat a real word of that note, so in a rare note a name can differ from the patient's other notes. Link records by the patient code, not by the invented name.

## 5. Stopping and resuming

After each chunk the job writes `<output>.checkpoint.json` (rows done, output size). If the job stops (power cut, Ctrl+C), run **the same command** with `--resume`. It checks that the input file has not changed (size and modification time) and that the settings are the same (system, model version, types left visible, mode, seed, text fields, column policy, patient field, date options and key; the key is checked through a keyed hash, never stored), removes any half-written chunk and continues. Without `--resume` an existing output is not overwritten unless you pass `--overwrite`.

Excel output is written only when the job finishes; until then the redacted rows are in `<output>.part.jsonl`.

## 6. The report

When the job finishes it writes `<output>.report.json` and deletes the checkpoint. The report holds only counts and settings, never cell text:

- `system`, `model_version` and `types_left_visible`;
- `records`, `text_cells_checked` (cells sent to the detector), `replacements_by_label` (how many of each label were replaced, whole-cell columns included);
- `records_per_hour_this_run`, `seconds_this_run`, `workers`, `device`, `mode`;
- for tables, `column_policy` (column names and actions) and `column_actions` (how many of each).

The counts are not an accuracy measure. Accuracy comes from comparing with human annotation: `privymed-pilot`, [pilot/VALIDATION_KIT.md](pilot/VALIDATION_KIT.md).

A person can check a random sample of the output and sign for it: [SIGNOFF.md](SIGNOFF.md).

## 7. Speed

Measured on the owner's laptop, not a server, **with the older model v1.2** (`docs/SCALE_BENCHMARK.md`; the same page compares v2.0 on smaller samples, where it was about 2x faster on the CPU and 1.0 to 1.3x on the GPU). One million v2.0 rows: NOT MEASURED. With v1.2, one million synthetic CSV rows with three free-text columns took 3 h 03 min on the laptop GPU (RTX 4050, 6 GB). On the CPU (8 cores) the rate was about 20,000 such rows per hour, and more worker processes did not raise it: the model already uses every core. Server speed: NOT MEASURED (launch plan 3.1).

## 8. Limits

- Only the first sheet of an Excel file is read; empty rows are dropped; formulas are read as their last saved value (a formula never calculated reads as empty); dates and times become ISO text; text that starts with "=" stays text; characters Excel cannot store (control characters) are removed.
- CSV rows with more cells than the header: the extra cells are sent to the detector. JSONL fields that hold something other than text (a number, a list, an object) stop the job with an error instead of being copied unchecked. Duplicate column names stop the job.
- The column guess is a heuristic (section 3).
- Surrogate mode (`--mode surrogate`) gives the same output again only with the same `--seed` (tested across workers and resume); without a seed it is random. Without `--patient-field`, surrogates are chosen per text, so the same name can get different surrogates in different rows.
- Urdu-script and Roman-Urdu names are a known gap of the model (launch plan 4.5).
- GPU memory use: NOT MEASURED. Parquet and databases: NOT IMPLEMENTED. Word and PDF files: [DOCUMENTS.md](DOCUMENTS.md).

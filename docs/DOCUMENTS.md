# Word and PDF files with `privymed-docs`

`privymed-docs` takes the text out of a folder of Word (`.docx`), PDF and text files, redacts it and writes new files.

Research prototype for **synthetic** text. Not a certified de-identification tool; no regulatory compliance is claimed.

```powershell
uv run --no-sync privymed-docs --input notes --output redacted --index private\index.csv
uv run --no-sync privymed-docs --input notes --output redacted --to docx --mode pseudonym
```

PDF needs `pypdfium2` (the `documents` group, installed by a plain `uv sync`). Word needs nothing extra.

## What comes out

- **New files, never edited copies.** Each output is built from the redacted text only. Author and title properties, tracked deletions, link targets, embedded files and images cannot pass through. Layout is lost too: a table row becomes one line with tabs.
- **Numbers instead of names.** A file name can hold a patient's name, so outputs are called `0001.txt`, `0002.txt` and so on, in random order. `--index` writes the list that links numbers to original names. It holds real names: keep it private, outside the output folder.
- **`report.json`**: counts, settings and a status for each number. No names and no text.

| Status | Meaning |
|---|---|
| `redacted` | the text was read and redacted |
| `partly read` | at least one PDF page has no text, probably a scan; that page is missing from the output |
| `no text found (a scan?)` | nothing to read; no output file |
| `not read` | damaged, password-protected, too large or an old format; the reason is given |

`images_not_read` counts pictures. A picture can hold text, such as a photographed lab slip. It is not read and not copied.

## Options

`--mode`, `--system`, `--also-redact`, `--key-file`, `--device`, `--date-order` and `--shift-dates` work as in [BATCH.md](BATCH.md). To keep one patient's files consistent, name the patients in a CSV with the columns `file,patient` and pass it as `--patients`.

## In the web app

A signed-in user can upload a `.docx` or `.pdf` (up to 2 MB and 10,000 characters) on **Process document**. The server returns the text, stores nothing and does not receive the file name. The page says how many pages and images were not read. Without sign-in, and in the public browser demo, only `.txt` is accepted.

## Limits

- Scans need OCR: NOT IMPLEMENTED. The old `.doc` format is not read: save it as `.docx`.
- PDF text comes in the file's own order. Columns and tables can come out mixed. Lines broken by the page width are joined again by a rule of thumb, because a name split over two lines is easier to miss.
- Detection accuracy on text from Word and PDF files: NOT MEASURED. The model was trained and tested on plain notes.
- At most 20 MB and 500 pages a file. A job cannot resume; run it again into a new folder.

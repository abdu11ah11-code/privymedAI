# Validation kit: measuring PrivyMed on a hospital's own notes

For PKLI P4 and launch plan task 3.8. The tool is `privymed-pilot`. It covers weeks 3 to 6 of the [pilot proposal](PILOT_PROPOSAL.md): the hospital's staff mark real notes by hand, half are locked away, and PrivyMed is measured once on the locked half.

**Status:** tried on synthetic notes only. **Do not use it on real notes before the hospital's ethics approval and data agreement are in place.** It runs on the hospital's own machine and sends nothing anywhere.

## Before you start

- A machine the hospital controls, with PrivyMed installed and model v2.0 present ([DEPLOY.md](../DEPLOY.md)). The marking page listens on that machine only and has **no sign-in**, so anyone who can use the machine can open it.
- An empty folder for the pilot, below called `W`, on an encrypted disk with access limited to the people named in the approval. **It holds full copies of the notes.** Delete it when the agreement says so.
- The [annotation guide](../ANNOTATION_GUIDE.md), adapted with the hospital, and PKLI's own list of fields to hide.
- Two annotators from the hospital, and one person to settle differences.
- The two targets agreed in writing. The report uses the proposal's: at most 2% of identifier characters left visible, and at most 5% of redacted text that was not an identifier. They are `MAX_MISSED` and `MAX_OVER` in `src/privymed/pilot.py`.

## Steps

Every command starts with `uv run --no-sync privymed-pilot` and takes `--work W`.

| # | Who | Command | What happens |
|---|---|---|---|
| 1 | Hospital | `import --work W --notes FOLDER` | Copies `.txt` files (UTF-8) or a JSONL file with a `text` field. Notes get neutral numbers in a random order, because a file name can hold a patient's name. Empty and duplicate notes are skipped |
| 2 | Each annotator | `annotate --work W --annotator sana` | Opens a marking page at `http://127.0.0.1:8770/`. Notes start **unmarked**. Every note is saved as you go |
| 3 | Hospital | `agreement --work W --a sana --b bilal` | How far the two agree, before anything is settled |
| 4 | Third person | `adjudicate --work W --a sana --b bilal` | Shows every mark that only one annotator made, to accept or reject. Saves as `final` |
| 5 | Hospital | `split --work W` | Draws the development and held-out halves at random. Works once |
| 6 | **Hospital** | Move the folders `W/heldout` and `W/all` | To a place PrivyMed staff cannot open. `all` holds every note, so it must go too |
| 7 | PrivyMed | `evaluate --work W --part dev` | Report on the development half, and `dev/errors.csv`: which note and position to look at, without the text |
| 8 | A reviewer | `annotate --work W --annotator nida --assist hybrid` | Starts from PrivyMed's own marks on development notes and times the checking. Kept apart: it can never become the reference |
| 9 | PrivyMed | Fix, then repeat 7 | Fixes are made and checked on the development half only |
| 10 | Both | Bring `W/heldout` back, then `evaluate --work W --part heldout --final` | **Runs once.** This is the pilot's result |

With one annotator, skip 3 and 4 and use `split --work W --annotator sana`. Say so in the report: without a second person there is no measure of how reliable the reference is.

## What the report says

`report.md` and `report.json`, counts only:

- identifier characters left visible, with a 95% interval, in total, for names, and for each type;
- redacted text that was not an identifier;
- how many notes had anything left visible at all;
- the two targets and whether each was met;
- on the development half, the median minutes per note by hand and when checking PrivyMed's output. Pauses count for at most one minute.

Ages, occupations and employers are left visible on purpose, so they are not counted. If the hospital wants them hidden, add `--also-redact AGE,OCCUPATION,EMPLOYER`.

## What the tool protects, and what it does not

- It refuses a second held-out run, and refuses a held-out file that changed after the split. This guards against mistakes, not against someone who edits or deletes files on purpose. Step 6 is what keeps the held-out notes unseen.
- **Several notes from one patient** can land in both halves. Import one note per patient, or say in the report that this was not done.
- For the timing comparison, use a reviewer who has not already marked the same notes.
- About 100 held-out notes give wide intervals, and rare types may appear only a few times. Read the counts, not only the percentages.
- Mark a value that runs over two lines as two pieces, one for each line.

## Rehearse

Use synthetic notes, for example the four in `pkli-demo/`:

```powershell
uv run --no-sync privymed-pilot import --work C:\pilot-rehearsal --notes pkli-demo
uv run --no-sync privymed-pilot annotate --work C:\pilot-rehearsal --annotator me
uv run --no-sync privymed-pilot split --work C:\pilot-rehearsal --annotator me
uv run --no-sync privymed-pilot evaluate --work C:\pilot-rehearsal --part dev
```

# PrivyMed pilot proposal

Starting values; the owner may change them per hospital. Fields marked [per hospital] are filled in for each hospital.

**For:** [per hospital: hospital or research office, contact person]
**From:** PrivyMed (company registration pending). Muhammad Abdullah, muhammadabduah26@gmail.com, +92 318 6134396
**Date:** [per hospital]

## Purpose

To find out, on the hospital's own notes and premises, whether PrivyMed removes personal identifiers well enough to support **[per hospital: the use case, e.g. sharing discharge summaries with an approved research team]**, and what would need to change first.

## Scope

- **Notes:** [per hospital: document types, e.g. discharge summaries and referral letters], about 200 notes for validation. Free text only; scanned images are out of scope unless agreed (OCR is not built).
- **Where:** on a server inside the hospital network. Notes never leave the hospital. PrivyMed staff work on site, or remotely only through access the hospital controls.
- **Who reviews:** [per hospital: named reviewers]. Every redacted note is checked by a person before any use outside the controlled setting.
- **Not in scope:** live clinical systems, patient care decisions, any automatic release of data without human review.

## Duration and steps

| Week | Step |
|---|---|
| 1 | Agreements signed (pilot agreement, data processing terms, ethics approval as required). Server prepared by hospital IT. |
| 2 | PrivyMed installed and checked on synthetic notes. Hospital accounts, roles and redaction policy set. |
| 3–4 | Hospital annotators mark identifiers by hand on a sample of real notes, following PrivyMed's annotation guide adapted with the hospital. The annotated notes are then split at random into a **development part** (about 100 notes) and a **held-out part** (about 100 notes). The hospital locks the held-out part away: PrivyMed staff do not see its notes or its results until the final measurement. The marking page, the split and the measurement are the `privymed-pilot` tool ([VALIDATION_KIT.md](VALIDATION_KIT.md)). |
| 5 | PrivyMed runs on the development part. Errors are studied, and any fixes are made and checked **on the development part only**. |
| 6 | The final version, fixed in advance, runs **once** on the held-out part, using PrivyMed's evaluator. That single result is the pilot's result. Then the validation report and review meeting: what was missed, what must change, go / no-go for wider use. |

The pilot takes 6 weeks.

## What the hospital provides

- A server or virtual machine inside the network. As a starting point: 4 CPU cores, 4 GB of memory and 5 GB of free disk. This is a suggestion, not a measured minimum. On a laptop, the detection model used at most 736 MB of memory and the model file is 497 MB (E-014). Speed and memory are measured on the hospital's server in week 2.
- An IT contact for installation and network rules.
- Annotators' time to mark the validation sample, and a clinical lead to resolve unclear cases.
- Ethics approval or a waiver, and a data agreement covering the notes.

## What PrivyMed provides

- Installation, configuration and training for reviewers and administrators.
- The annotation guide, the evaluation scripts and the validation report.
- Fixes for problems found, released as new versions. Fixes are developed and checked only on the development part. The held-out part is measured once, at the end, so its result is not flattered by tuning.
- **Price:** the first pilot is free. The hospital provides the server and the annotators' time.
- **Support:** on weekdays, with a reply within one working day.
- **Liability and insurance:** set in the pilot agreement, on a lawyer's advice.

## Success criteria (agreed before the pilot starts)

Targets to be agreed with the hospital. Measured once, at the end, on the locked held-out part of the hand-annotated sample:

1. **Missed identifiers:** at most 2% of identifier characters left visible. These are measured per type, and names are reported separately.
2. **Over-redaction:** at most 5% of redacted text that was not an identifier, so the notes stay useful.
3. **Reviewer effort:** median minutes per note with PrivyMed versus by hand, measured on a set of notes agreed with the hospital.
4. **Operation:** no document text in any PrivyMed log or database, checked by hospital IT.

PrivyMed's published numbers come from synthetic text. The pilot's numbers will be the first on real notes, and they may be worse.

## After the pilot

- A written validation report for the hospital.
- With the hospital's permission, a summary of the results that does not name the hospital may be used as a reference. The wording is set in the pilot agreement.

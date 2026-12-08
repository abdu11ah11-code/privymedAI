# PrivyMed pilot proposal (draft for the owner to edit)

**For:** [OWNER: hospital or research office, contact person]
**From:** [OWNER: company name, contact]
**Date:** [OWNER]

## Purpose

To find out, on the hospital's own notes and premises, whether PrivyMed removes personal identifiers well enough to support **[OWNER: the use case, e.g. sharing discharge summaries with an approved research team]**, and what would need to change first.

## Scope

- **Notes:** [OWNER: document types, e.g. discharge summaries and referral letters], about [OWNER: number] notes for validation. Free text only; scanned images are out of scope unless agreed (OCR is not built).
- **Where:** on a server inside the hospital network. Notes never leave the hospital. PrivyMed staff work on site, or remotely only through access the hospital controls.
- **Who reviews:** [OWNER/hospital: named reviewers]. Every redacted note is checked by a person before any use outside the controlled setting.
- **Not in scope:** live clinical systems, patient care decisions, any automatic release of data without human review.

## Duration and steps

| Week | Step |
|---|---|
| 1 | Agreements signed (pilot agreement, data processing terms, ethics approval as required). Server prepared by hospital IT. |
| 2 | PrivyMed installed and checked on synthetic notes. Hospital accounts, roles and redaction policy set. |
| 3–4 | Hospital annotators mark identifiers by hand on a sample of real notes, following PrivyMed's annotation guide adapted with the hospital. The annotated notes are then split at random into a **development part** and a **held-out part**, [OWNER + hospital: e.g. 30% / 70%]. The hospital locks the held-out part away: PrivyMed staff do not see its notes or its results until the final measurement. |
| 5 | PrivyMed runs on the development part. Errors are studied, and any fixes are made and checked **on the development part only**. |
| 6 | The final version, fixed in advance, runs **once** on the held-out part, using PrivyMed's evaluator. That single result is the pilot's result. Then the validation report and review meeting: what was missed, what must change, go / no-go for wider use. |

[OWNER: adjust the length; six weeks is a placeholder.]

## What the hospital provides

- A server or virtual machine inside the network: [OWNER: minimum CPU, memory and disk, once the CPU benchmark (task 2.3) is done].
- An IT contact for installation and network rules.
- Annotators' time to mark the validation sample, and a clinical lead to resolve unclear cases.
- Ethics approval or a waiver, and a data agreement covering the notes.

## What PrivyMed provides

- Installation, configuration and training for reviewers and administrators.
- The annotation guide, the evaluation scripts and the validation report.
- Fixes for problems found, released as new versions. Fixes are developed and checked only on the development part. The held-out part is measured once, at the end, so its result is not flattered by tuning.
- [OWNER: support hours, price or free pilot, liability, insurance].

## Success criteria (agreed before the pilot starts)

Measured once, at the end, on the locked held-out part of the hand-annotated sample:

1. **Missed identifiers:** at most [OWNER + hospital: X]% of identifier characters left visible. These are measured per type, and names are reported separately.
2. **Over-redaction:** at most [X]% of redacted text that was not an identifier, so the notes stay useful.
3. **Reviewer effort:** median minutes per note with PrivyMed versus by hand, measured on [N] notes.
4. **Operation:** no document text in any PrivyMed log or database, checked by hospital IT.

PrivyMed's published numbers come from synthetic text. The pilot's numbers will be the first on real notes, and they may be worse.

## After the pilot

- A written validation report for the hospital.
- With the hospital's permission, an anonymous summary of the results may be used as a reference. [OWNER: confirm wording in the agreement.]

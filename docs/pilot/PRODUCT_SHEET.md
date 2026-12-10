# PrivyMed: product sheet (draft for the owner to edit)

**PrivyMed detects and redacts personal identifiers in clinical text, on your own server.**

## The problem

Hospitals and research offices need clinical notes for research, audit, teaching and software testing. The notes are full of names, phone numbers, CNICs, dates and addresses. Removing them by hand is slow and inconsistent. Simple find-and-replace misses names written in free text.

## What PrivyMed does

- **Finds nine kinds of identifier:** patient and staff names, dates, phone numbers, CNICs, email addresses, record numbers, hospitals and addresses.
- **Replaces them in one of three ways:** a numbered label (`[PATIENT_1]`), a mask (`█████`), or a realistic invented value.
- **Puts a reviewer in charge.** Original and redacted text are shown side by side. The reviewer adds or removes highlights before anything is released.
- **Enforces the institute's policy** for which identifier types are redacted and how. Names can never be switched off.
- **Keeps an audit trail of counts only:** who redacted how many entities of which types, and when. Never the text.

## Why it is different

- **Built for Pakistani clinical text.** It recognises CNICs, Pakistani phone formats, local names, hospitals and addresses, alongside international formats.
- **Combines a fine-tuned model with checked rules**, chosen by comparing six approaches on the same benchmark, from rules alone to a local language model.
- **Honest numbers.** Every published result comes from a script in the public repository. In the one final test, on synthetic notes written in unseen styles, the hybrid system (detection model v1.0) left 1.2% of identifier characters visible. That is why a reviewer stays in the loop. The current model, v1.2, was measured on development data only and has no test-set numbers.
- **Runs inside your network.** It is one container on your server. Redaction stores no document text. The model can be served from an internal mirror (NOT IMPLEMENTED yet: a fully offline installer).

## What it is not

- It is not a certified de-identification tool, and no regulatory compliance is claimed.
- De-identification is not anonymisation: rare conditions, ages and small places can still identify a person.
- It has not yet been validated on real hospital notes. The pilot is where that happens.

## Status

- Release 1.2.1, detection model v1.2. A research prototype with a public demo on synthetic text: **https://huggingface.co/spaces/faceabdu11aahh/privymed**.
- Not yet available: single sign-on, multi-factor authentication, batch processing of many files, PDF/DOCX input. These are planned for the pilot and launch phases.

**Contact:** PrivyMed (company registration pending). Muhammad Abdullah, muhammadabduah26@gmail.com, +92 318 6134396

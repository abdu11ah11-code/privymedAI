---
license: apache-2.0
language: en
library_name: onnxruntime
pipeline_tag: token-classification
base_model: OpenMed/OpenMed-PII-SuperClinical-Small-44M-v1
tags:
  - de-identification
  - pii
  - ner
  - synthetic-data
  - onnx
---

# PrivyMed detection model v2.0 (ONNX fp32): 19-type PII token classifier for synthetic clinical-style text

A fine-tuned version of [OpenMed-PII-SuperClinical-Small-44M-v1](https://huggingface.co/OpenMed/OpenMed-PII-SuperClinical-Small-44M-v1) (OpenMed Science, Apache-2.0; base model microsoft/deberta-v3-small), trained by PrivyMed on a **fully synthetic** corpus of Pakistani and international clinical-style notes with a new 19-type head. Exported to ONNX (fp32); runs with ONNX Runtime, no PyTorch needed.

**Types:** PATIENT, STAFF, DATE, PHONE, EMAIL, CNIC, ID, ADDRESS, HOSPITAL, AGE, GOV_ID, FINANCIAL, VEHICLE, WEB, DEVICE_ID, LOCATION, OCCUPATION, EMPLOYER, GROUP (definitions: `docs/CATEGORIES_V2.md` in the code repository).

- **Code, data generator, experiments:** https://github.com/abdu11ah11-code/privymedAI (`docs/EXPERIMENTS.md`, E-016 to E-023; `docs/MODEL_BAKEOFF.md`)
- **Files:** `model.fp32.onnx`; `model.web.onnx` (144 MB, for the [in-browser demo](https://huggingface.co/spaces/faceabdu11aahh/privymed): the same model with int8 stored weights and fp32 arithmetic) and `privymed_web_record.json` (its SHA-256); `tokenizer.json`, `tokenizer_config.json`; `config.json` (label map); `privymed_train_record.json` (training configuration and dataset hashes); `privymed_onnx_record.json` (SHA-256 of every file, logit parity with PyTorch); `NOTICE`; `LICENSE` (Apache-2.0).
- **No training data is included.**

## Intended use

A research artefact and the detection model of the PrivyMed research prototype, which pairs it with rules (the "v2 hybrid"). **Not for real patient data without validation on that data.** Not a certified de-identification tool; no regulatory compliance is claimed. De-identification is not anonymisation.

## Results (synthetic data only)

| Set | System | Strict F1 | Identifier characters missed | Source |
|---|---|---:|---:|---|
| eval-v2, held out, run once (1,500 notes) | this model + v2 rules | 0.976 | 74 of 260,883 (default-redacted types) | E-020 |
| eval-v2, same run | this model alone | 0.955 | 226 of 260,883 (default-redacted types) | E-020 |
| dev (900 notes) | this model + v2 rules, incl. a later rule (H) | 0.974 | 439 of 163,495 (all types) | E-023 |

- eval-v2 holds template families and word lists never used for training or rule writing, but comes from the same synthetic generator and author; it was run once, before rule H was added. The dev numbers were used during development and are optimistic.
- Weakest type: GROUP (religion, sect, caste, ethnicity), F1 0.406 on eval-v2 with the v2 rules; 0.928 on dev after rule H (dev only).
- **Not tested on real clinical notes.** Urdu-script and Roman-Urdu names are a known gap.
- ONNX fp32 matches PyTorch span for span on all 900 dev notes (E-022, E-023). A dynamic int8 version was not good enough (1.08% of characters missed on dev) and is not published.
- `model.web.onnx` with the same rules, in the browser: strict F1 0.974 and 468 of 163,495 characters missed on the same dev notes (0.29%, against 0.27% for fp32; E-024).

## Licence and attribution

Apache License 2.0 (`LICENSE`). This is a modified version of OpenMed-PII-SuperClinical-Small-44M-v1 by OpenMed Science: its classification head was replaced and the model was fine-tuned on PrivyMed's synthetic data. See `NOTICE`.

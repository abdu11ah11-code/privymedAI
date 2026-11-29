---
license: mit
language: en
library_name: onnxruntime
pipeline_tag: token-classification
tags:
  - de-identification
  - pii
  - ner
  - synthetic-data
  - onnx
---

# PrivyMed RoBERTa (ONNX fp32): PII token classifier for synthetic clinical-style text

A `roberta-base` token classifier fine-tuned on a **fully synthetic** corpus of Pakistani and international clinical-style notes. It tags 9 entity types: PATIENT, STAFF, DATE, PHONE, EMAIL, CNIC, ID, ADDRESS and HOSPITAL. It is exported to ONNX (fp32) and runs with ONNX Runtime; PyTorch isn't needed.

- **Training and evaluation code, data generator, experiments:** https://github.com/abdu11ah11-code/privymedAI (`docs/EXPERIMENTS.md`, E-003…E-010)
- **Files:**
  - `model.fp32.onnx`, plus `model.int8.onnx` (dynamic int8 for in-browser use; run one window per call, because its output depends on the batch);
  - `tokenizer.json` and `tokenizer_config.json`;
  - `config.json` (label map);
  - `privymed_train_record.json` (training configuration, data hashes);
  - `privymed_onnx_record.json` (export, SHA-256 of every file, logit parity with PyTorch).

## Intended use

A research and teaching artefact: comparing de-identification approaches, and running the PrivyMed demo. **Not for real patient data.** It is not a certified de-identification tool, and no regulatory compliance is claimed.

## Results

Only development-split numbers exist at the time of writing. The held-out test sets (in-format test-ID and out-of-format test-OOD) are evaluated once, in Milestone 8, and this card will be updated with those numbers.

| Split | Strict F1 | Leaked PII characters | Source |
|---|---:|---:|---|
| dev (600 synthetic documents), fp32 | 0.984 | 13 of 105,050 | E-009 (`reports/eval/onnx_v1_dev_variantfp32.json`) |
| dev, int8 + name filter, in the browser (WASM) | 0.9918 | 22 of 105,050 | E-011 (`reports/eval/browser_parity_dev_int8.json`) |

The ONNX fp32 model reproduces the PyTorch checkpoint span for span on all 600 dev documents (E-009).

## Limitations

- **Synthetic training data only:** a template generator with finite name pools, plus noise. Performance on real clinical text is **not measured** and is expected to be lower.
- **Unseen formats:** robustness to them is measured on test-OOD (Milestone 8), not yet.
- **Coverage:** de-identification of the 9 types is not anonymisation. Quasi-identifiers (rare diagnoses, ages, small towns) are not covered.

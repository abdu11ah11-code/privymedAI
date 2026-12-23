---
title: PrivyMed
emoji: 🩺
colorFrom: blue
colorTo: indigo
sdk: static
app_file: index.html
pinned: false
license: mit
models:
  - faceabdu11aahh/privymed-openmed-v2-onnx
short_description: Redact PII in synthetic clinical text, in your browser
---

# PrivyMed: in-browser demo

Paste a **synthetic** clinical-style note and PrivyMed finds 19 types of personal information (patient and staff names, dates, phone numbers, emails, CNICs, record IDs, addresses, hospitals, ages, passports and other government IDs, bank and card numbers, vehicles, web addresses, device serials, places, occupations, employers, and religion or caste), then masks it or replaces it with labels.

- **Runs entirely in your browser.** The model (OpenMed PII SuperClinical Small, Apache-2.0, fine-tuned by PrivyMed; about 144 MB) is downloaded once from [faceabdu11aahh/privymed-openmed-v2-onnx](https://huggingface.co/faceabdu11aahh/privymed-openmed-v2-onnx) and runs with ONNX Runtime Web. **Your text is never sent anywhere.**
- **Research prototype for synthetic text only.** Do not enter real patient data. This is not a certified de-identification tool, and no regulatory compliance is claimed.
- **The browser system** (detection model v2.0) is the server's hybrid: the same model with its stored weights compressed to int8, plus the same rules. On the synthetic development notes it reaches strict F1 0.974 and misses 468 of 163,495 identifier characters, against 439 for the server version (E-024). These notes were used during development, so the numbers are optimistic. It has not been tested on real clinical notes, and names in Urdu script or Roman Urdu are a known gap. The server version adds institute policies and fake-value replacement.
- **Source, evaluation and every reported number:** https://github.com/abdu11ah11-code/privymedAI

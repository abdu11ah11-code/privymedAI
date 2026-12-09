---
title: PrivyMed
emoji: 🩺
colorFrom: blue
colorTo: indigo
sdk: static
app_file: index.html
pinned: false
license: mit
short_description: Redact PII in synthetic clinical text, in your browser
---

# PrivyMed: in-browser demo

Paste a **synthetic** clinical-style note and PrivyMed finds personal information (patient and staff names, dates, phone numbers, emails, CNICs, record IDs, addresses, hospitals), then masks it or replaces it with labels.

- **Runs entirely in your browser.** The model (a fine-tuned RoBERTa, quantised to int8, about 125 MB) is downloaded once from [faceabdu11aahh/privymed-roberta-onnx](https://huggingface.co/faceabdu11aahh/privymed-roberta-onnx) and runs with ONNX Runtime Web. **Your text is never sent anywhere.**
- **Research prototype for synthetic text only.** Do not enter real patient data. This is not a certified de-identification tool, and no regulatory compliance is claimed.
- **The browser system** (release 1.2.0, detection model v1.2) is RoBERTa int8 plus a name filter, word-edge snapping, a clinical-code filter and a rule that rejoins identifiers split at punctuation. On the synthetic dev set it reaches strict F1 0.994 and misses 13 of 105,050 PII characters (E-015). There are no test-set numbers for v1.2. The full server version adds regex rules and fake-value replacement (E-007).
- **Source, evaluation and every reported number:** https://github.com/abdu11ah11-code/privymedAI

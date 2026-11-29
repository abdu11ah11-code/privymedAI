---
title: PrivyMed
emoji: 🩺
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
license: mit
short_description: Detect and redact PII in synthetic clinical-style text
---

# PrivyMed demo

Paste a **synthetic** clinical-style note and PrivyMed finds personal information (patient and staff names, dates, phone numbers, emails, CNICs, record IDs, addresses, hospitals). It then masks the information, labels it, or replaces it with realistic fake values.

- **Research prototype for synthetic text only.** Do not enter real patient data. This is not a certified de-identification tool, and no regulatory compliance is claimed.
- **Nothing is stored.** Text is processed in memory for each request; it is never logged, stored or cached.
- **Model:** a fine-tuned RoBERTa token classifier (ONNX) plus three rules, compared against regex, Presidio and a local LLM on a synthetic benchmark.
- **Source, evaluation and every reported number:** https://github.com/abdu11ah11-code/privymedAI

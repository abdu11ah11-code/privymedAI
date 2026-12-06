# Release notes

PrivyMed carries two version numbers (launch plan task 2.4):

- **Release** (`1.0.0`): the application as a whole, in semantic versioning. Same as the package version in `pyproject.toml`; full change list in `CHANGELOG.md`.
- **Detection model** (`v1.0`): the detectors, rules, prompts and checkpoints. A change to any of them is a new model version (`v1.1`, ...), developed and evaluated on dev only. The test sets were used once, at Milestone 8, and are spent, so an accuracy claim for a model after v1.0 needs a new evaluation set (launch plan rule 2, task 3.8).

Both are shown in the API (`/api/health`, `/api/systems`, and `model_version` on every redaction result) and in the footer of the website and the workspace. The single source is `src/privymed/release.py`; `web/src/version.ts` repeats it and `tests/test_release.py` checks that every copy agrees.

## 1.0.0, detection model v1.0 (2026-12-06)

**Detection model v1.0 is the set of systems evaluated once at Milestone 8** (E-012, `docs/EXPERIMENTS.md`; results and limits in `docs/REPORT.md`):

| System | What it is |
|---|---|
| Regex | Hand-written patterns; every cue occurs in train or dev text |
| Presidio | Microsoft Presidio with the project's recognisers |
| RoBERTa | Fine-tuned `roberta-base`, checkpoint `roberta_s7` |
| DeBERTa | Fine-tuned `deberta-v3-base`, checkpoint `deberta_s42` |
| Qwen LLM | Qwen 3.5 4B (local, Ollama), prompt v2 |
| Hybrid | `roberta_s7` plus rules A (standalone-letter name filter), B (regex snap) and C (regex additions) |

Pre-registered in `configs/selected_models.yaml` before any test data was read.

**What each build runs:**

- **Server app (default system: hybrid).** RoBERTa runs on ONNX Runtime fp32. On all 600 dev documents its output is identical to the PyTorch hybrid that was evaluated at Milestone 8 (E-010). "RoBERTa only" and "Regex rules" are also offered.
- **In-browser demo (static Space).** RoBERTa **int8** with rule A only. This variant was **not** part of the Milestone 8 evaluation; it was measured on dev only (E-011). The footer says "in-browser int8 variant".

**Limits that apply to v1.0:**

- All data is synthetic. Test-ID shares its formats with training data; test-OOD shows how much every system drops on unseen formats.
- Known errors to be fixed in model v1.1 (launch plan task 1.4):
  - spans that end inside a word;
  - spans that include whitespace;
  - clinical codes (ICD-10, ECG leads) redacted as IDs;
  - one person can receive several numbered labels.

**Application in 1.0.0:**

- Redaction in mask, label and surrogate modes, with in-session review and correction.
- Institute accounts: five roles, policies, audit log and admin log.
- Synthetic dataset catalog.
- Institute dataset library. Uploads are off in hospital deployments, and the Dockerfile sets `PRIVYMED_UPLOADS=0`.
- Public landing page.

Details are in `CHANGELOG.md`.

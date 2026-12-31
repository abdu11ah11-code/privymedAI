# PrivyMed

**Detecting and redacting personal information in clinical-style text: a reproducible comparison of rules, Microsoft Presidio, fine-tuned transformers, a local LLM and a hybrid system.**

> ⚠️ **Research and educational prototype.** All data is synthetic. PrivyMed is not a certified clinical privacy product, makes no HIPAA/GDPR compliance claims, and automatic detection can miss sensitive information.

- **Live demo (in-browser inference; detection model v2.0, 19 types, E-024):** https://huggingface.co/spaces/faceabdu11aahh/privymed. Every deploy is checked with `web/scripts/space_check.mjs` ([docs/WEB.md](docs/WEB.md)). This in-browser copy was measured on dev only and has no test-set numbers.
- **Models (ONNX):** v2.0 https://huggingface.co/faceabdu11aahh/privymed-openmed-v2-onnx, v1.2 https://huggingface.co/faceabdu11aahh/privymed-roberta-onnx
- **Full results report:** [docs/REPORT.md](docs/REPORT.md)

![Server web app demo: a synthetic discharge summary with the entities detected by the hybrid system](docs/screenshots/demo.png)

## Final results (Milestone 8, one run on frozen test sets)

Six systems, chosen on the dev split before any test data was read, scored once on two frozen test sets ([E-012](docs/EXPERIMENTS.md), `reports/eval/final/m8_final.json`). Strict micro F1 (exact boundaries and type) with 95% document-bootstrap intervals.

| System | test-ID strict F1 [95% CI] | test-OOD strict F1 [95% CI] | PII characters missed, test-OOD |
|---|---|---|---:|
| Regex rules | 0.9071 [0.9023, 0.9121] | 0.5127 [0.4915, 0.5365] | 53.6% |
| Microsoft Presidio | 0.6793 [0.6733, 0.6855] | 0.5305 [0.5047, 0.5566] | 18.0% |
| RoBERTa-base (fine-tuned) | 0.9850 [0.9824, 0.9874] | 0.8074 [0.7843, 0.8299] | 1.3% |
| **DeBERTa-v3-base (fine-tuned)** | **0.9952 [0.9940, 0.9963]** | **0.8515 [0.8312, 0.8704]** | **1.0%** |
| Qwen 3.5 4B, local LLM (few-shot) | 0.9301 [0.9251, 0.9346] | 0.8200 [0.7987, 0.8404] | 5.9% |
| Hybrid: RoBERTa + 3 rules | 0.9890 [0.9871, 0.9909] | 0.8318 [0.8087, 0.8540] | 1.2% |

- **test-ID** (1,000 notes): template families never seen in training, in formats that occur in training.
- **test-OOD** (201 notes): written by a local LLM in unseen styles. Gold labels reviewed by Claude (Anthropic) under the documented protocol ([docs/OOD.md](docs/OOD.md)); a random sample of 20 notes checked by the owner, agreement 77.7%.
- **Hybrid backbone:** scored with the PyTorch RoBERTa. The web app runs the same checkpoint in ONNX, which matched PyTorch on all 600 dev notes (E-010); ONNX was not run on test.
- **What it shows:** fine-tuned transformers are near-perfect in format but lose 14–18 F1 points on unseen styles. Rules collapse out of format. The LLM generalises best relative to its in-format score but misses the most characters among the learned systems. A pre-registered sensitivity analysis over three versions of the test-OOD gold left the ranking unchanged except for one swap whose confidence interval includes 0.

## What is in the repository

| Part | Where | Notes |
|---|---|---|
| Span schema and detector contract | `src/privymed/schema.py`, `detectors/base.py` | Character-offset spans are the single source of truth |
| Synthetic data engine | `data_generation/` | 29 template families, Pakistani + international entities, splits by family ([ADR-003](docs/ARCHITECTURE.md)) |
| Evaluator | `evaluation/` | Strict / boundary / partial / overlap matching, leak rate, bootstrap CIs ([docs/EVALUATION.md](docs/EVALUATION.md)) |
| Systems | `detectors/`, `llm/`, `hybrid/` | Regex, Presidio, token classifiers, Ollama LLM, hybrid |
| Redaction | `redaction/` | Mask, label or realistic-surrogate output; text outside spans kept byte for byte ([docs/REDACTION.md](docs/REDACTION.md)) |
| ONNX | `onnx/` | fp32 identical to PyTorch on dev; int8 4x smaller ([docs/ONNX.md](docs/ONNX.md)) |
| Web app | `api/`, `web/` | FastAPI + React, institute accounts and roles, no request text logged ([docs/WEB.md](docs/WEB.md)) |

## Entity schema

| Type | Covers |
|---|---|
| PATIENT | Patient and family-member names |
| STAFF | Doctor, nurse and other staff names |
| DATE | Dates, including dates of birth |
| PHONE | Phone numbers |
| EMAIL | Email addresses |
| CNIC | Pakistani national identity numbers |
| ID | MRNs, patient IDs, record identifiers |
| ADDRESS | Street addresses and locations |
| HOSPITAL | Hospitals, clinics, labs |

## Reproduce

Windows 11, Python 3.12 via [uv](https://docs.astral.sh/uv/), a 6 GB NVIDIA GPU for training.

```powershell
uv sync                                                  # install
uv run privymed-generate --config configs/data_v1.yaml   # synthetic dataset v1 (byte-identical)
uv run privymed-eval --system regex --split dev          # any system on dev
bash scripts/run_m4_grid.sh                              # train the 9 transformer runs
uv run pytest; uv run ruff check .; uv run mypy          # checks
```

The test sets are sealed: the evaluation runner refuses them without `--final`, and the one-time final run (`privymed-final`) has already been done.

### Run the web app without training a model

After `uv sync`, use PowerShell from the repository root with Node.js 20 or newer.
The first run downloads the published ONNX models and builds the frontend.

```powershell
$env:PRIVYMED_MODEL_REPO = "faceabdu11aahh/privymed-roberta-onnx"
$env:PRIVYMED_MODEL_V2_REPO = "faceabdu11aahh/privymed-openmed-v2-onnx"
uv run python scripts/fetch_model.py
cd web
npm ci
npm run build
cd ..
uv run privymed-serve
```

Open http://127.0.0.1:8000. For subsequent runs, start the server with `uv run privymed-serve`.
See [Web application](docs/WEB.md) for settings and [Deployment](docs/DEPLOY.md) for model versions.

## Documentation

- [Results report](docs/REPORT.md) · [Experiments log](docs/EXPERIMENTS.md) · [Evaluation protocol](docs/EVALUATION.md)
- [Architecture and decisions](docs/ARCHITECTURE.md) · [Annotation guide](docs/ANNOTATION_GUIDE.md) · [test-OOD set](docs/OOD.md)
- [Web app](docs/WEB.md) · [Threat model](docs/THREAT_MODEL.md) · [Deployment](docs/DEPLOY.md)
- [Roadmap](docs/ROADMAP.md) · [Project status](docs/PROJECT_STATUS.md) · [Changelog](CHANGELOG.md) · [Release notes](docs/RELEASES.md)
- [Security and privacy summary](docs/SECURITY_SUMMARY.md) · [Model choice](docs/MODEL_CHOICE.md) · [Design system](docs/DESIGN.md) · [Pilot pack](docs/pilot/)

## License

MIT — see [LICENSE](LICENSE).

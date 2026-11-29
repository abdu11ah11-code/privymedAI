# Deployment (Milestone 11)

The web app (`docs/WEB.md`) is deployed as a **Hugging Face Space** using the Docker SDK. The ONNX model is published as a **Hugging Face model repo**, and the Space downloads it at start-up.

## What is already done (no account needed)

- **`Dockerfile`:** a Node stage builds the React UI, and a slim Python stage installs only the `api` dependency group: FastAPI, uvicorn, ONNX Runtime and tokenizers. There is **no PyTorch** in the image. It runs as uid 1000 on port 7860, with a health check.
- **Verified locally (Docker is not installed here, so the image itself was not built):** a fresh virtual environment with only base + `api` (251 MB) served the page and redacted with all three systems. torch, transformers, Presidio and spaCy were absent.
- **`scripts/fetch_model.py`:** downloads the model files from `PRIVYMED_MODEL_REPO` at start-up. It refuses a model whose SHA-256 differs from the export record, and is tested with local `file://` sources.
- **`deploy/space/README.md`:** the Space card. Its YAML header sets `sdk: docker` and `app_port: 7860`.
- **`deploy/model/README.md`:** the model card, with dev results only until Milestone 8.

## Steps that need the owner's Hugging Face account

1. **Create an account** at huggingface.co, and an access token with *write* scope (Settings → Access Tokens). Keep the token private; never commit it.
2. **Log in once on this machine:** `uv run --with huggingface_hub hf auth login`. This stores the token in your user profile, not in the repository.
3. **Create the model repo and upload the model** (public, so the Space can download it without a token):
   ```powershell
   uv run --with huggingface_hub hf repo create privymed-roberta-onnx --repo-type model
   uv run --with huggingface_hub hf upload <user>/privymed-roberta-onnx models/onnx/roberta_s7 . --include "model.fp32.onnx" "tokenizer*.json" "config.json" "privymed_*_record.json"
   uv run --with huggingface_hub hf upload <user>/privymed-roberta-onnx deploy/model/README.md README.md
   ```
4. **Create the Space** (Docker SDK, free CPU hardware) and push the app files to it: the `Dockerfile`, `.dockerignore`, `pyproject.toml`, `uv.lock`, `LICENSE`, `src/`, `configs/`, `scripts/fetch_model.py` and `web/` (without `node_modules`), plus `deploy/space/README.md` saved as `README.md`.
5. **Configure the Space:** set the variable `PRIVYMED_MODEL_REPO=<user>/privymed-roberta-onnx` in its settings, then let it build.
6. **Verify** before announcing it:
   - `/api/health` reports every system as available;
   - the page loads, and a synthetic example redacts in each mode;
   - the logs show requests (method, path, status) but no text.
   - Record the checks in `docs/PROJECT_STATUS.md`.

Steps 3–5 can be scripted once the account exists. The `hf` commands above are NOT VERIFIED: they were written without an account. The Hugging Face CLI (formerly `huggingface-cli`) has changed names and flags over time, so check `hf --help` and `hf upload --help` before running them.

## Not verified yet

- **The Docker image build.** Docker is not installed on the development machine; the Space builds the image.
- **Performance on Space hardware:** latency and memory are NOT MEASURED. The figures in E-009 are from a Ryzen 7 laptop.
- **Persistent storage:** none is needed. The model is re-downloaded on a cold start, and nothing else is stored.

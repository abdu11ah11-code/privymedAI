# Deployment (Milestone 11)

## What is live

| What | Where | Status |
|---|---|---|
| Model (ONNX fp32 + int8, tokenizer, records, card) | https://huggingface.co/faceabdu11aahh/privymed-roberta-onnx | Public |
| Public demo (static, in-browser inference) | https://huggingface.co/spaces/faceabdu11aahh/privymed | Running. A full in-browser run is NOT VERIFIED in a real browser yet (E-011). |

Hugging Face requires a paid plan for Docker Spaces (it returned 402 when we tried). The public demo is therefore a free **static** Space:

- the visitor's browser downloads the int8 model once and runs it with ONNX Runtime Web;
- **text never leaves the device**;
- the static build has no accounts.

The browser system (model v1.2) is RoBERTa int8 plus rules A, D, E and F: dev strict F1 0.9938 and 13 leaked characters, compared with 0.9961 and 7 for the full server hybrid (E-015).

## Updating the public demo

```powershell
cd web; npm ci; npm run build:static; cd ..
# stage web/dist-static plus deploy/space/README.md (as README.md), then:
uvx --from huggingface_hub hf upload faceabdu11aahh/privymed <staging dir> . --repo-type space
```

## Server app (accounts, full hybrid, surrogate mode)

The FastAPI app (`docs/WEB.md`) runs anywhere a server can:

- locally: `uv run privymed-serve`;
- in the `Dockerfile` image (no PyTorch; the model is fetched and SHA-checked at start-up from `PRIVYMED_MODEL_REPO`);
- on a paid Docker Space or any container host.

For institutional use, set:

- `PRIVYMED_REQUIRE_LOGIN=1` (already set in the Dockerfile);
- `PRIVYMED_SECURE_COOKIES=1` behind HTTPS (already set in the Dockerfile);
- `PRIVYMED_FORWARDED_ALLOW_IPS` to the reverse proxy's address;
- `PRIVYMED_UPLOADS=0` (already set in the Dockerfile), which turns dataset uploads off: no new datasets or files; existing ones stay browsable, downloadable and deletable. Owner decision 2026-12-06: uploads are off in hospital deployments; the dataset library is for synthetic data on the demo only.

See `docs/THREAT_MODEL.md`.

## Not verified

- The Docker image has not been built on this machine (Docker is not installed here).
- Server performance on any hosting hardware is NOT MEASURED. E-014 measured the hybrid CPU-only on a Ryzen 7 laptop (`scripts/benchmark_cpu.py`): with `PRIVYMED_THREADS=2`, about 13,400 dev-length notes per hour, peak 736 MB. Run the same script on the target server.

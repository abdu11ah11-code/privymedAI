# Deployment (Milestone 11)

## What is live

| What | Where | Status |
|---|---|---|
| Model (ONNX fp32 + int8, tokenizer, records, card) | https://huggingface.co/faceabdu11aahh/privymed-roberta-onnx | Public |
| Model v2.0 (ONNX fp32, tokenizer, records, NOTICE, licence, card) | https://huggingface.co/faceabdu11aahh/privymed-openmed-v2-onnx | Public |
| Public demo (static, in-browser inference) | https://huggingface.co/spaces/faceabdu11aahh/privymed | Running. A full in-browser run is NOT VERIFIED in a real browser yet (E-011). |

Hugging Face requires a paid plan for Docker Spaces (it returned 402 when we tried). The public demo is therefore a free **static** Space:

- the visitor's browser downloads the model (`model.web.onnx`, 144 MB) once and runs it with ONNX Runtime Web;
- **text never leaves the device**;
- the static build has no accounts.

The browser system is model v2.0 with all its rules (E-024): strict F1 0.974 and 468 of 163,495 characters missed on v2 dev, against 439 for the server hybrid. Up to 2026-12-23 the demo ran model v1.2 (E-015).

## Updating the public demo

If the model changed, build the browser copy and upload it to the model repository **before** the Space:

```powershell
uv run python -m privymed.onnx.web            # model.web.onnx + privymed_web_record.json
uv run python scripts/export_browser_rules.py # if a rule changed
uv run python scripts/browser_parity.py       # browser against Python on v2 dev
```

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

## Model v2.0 on a server (release 1.3.0)

- The default system "hybrid" is model v2.0 (OpenMed PII Small, 19 types) and needs `models/onnx/openmed_small_v2_s42` (`model.fp32.onnx`, 566 MB, plus the tokenizer and export record). Model v1.2 (`models/onnx/roberta_s7`) is still required for the `hybrid_v1` and `onnx` systems.
- `scripts/fetch_model.py` fetches both: v1.2 from `PRIVYMED_MODEL_REPO` / `PRIVYMED_MODEL_URL` (required), v2.0 from `PRIVYMED_MODEL_V2_REPO` / `PRIVYMED_MODEL_V2_URL` (optional). Each model is checked against the SHA-256 in its export record, also when it is already on disk, so a model copied onto an offline server is verified without network access. With no v2.0 model the default "hybrid" is served by v1.2 and each result names the model version.
- **Public model repository (owner approval 2026-12-18):** https://huggingface.co/faceabdu11aahh/privymed-openmed-v2-onnx holds the v2.0 export (fp32), its records, `NOTICE`, the Apache-2.0 `LICENSE` and the model card (`deploy/model_v2/README.md`); no training data. The Dockerfile sets `PRIVYMED_MODEL_V2_REPO` to it; `fetch_model.py` checks the SHA-256 against the downloaded export record. For an on-premises install the export can still be copied onto the server.

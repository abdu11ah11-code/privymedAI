# Web application (Milestone 10)

A FastAPI backend and a React frontend, served together by one process.

## Run locally

```powershell
uv run privymed-onnx-export          # once: builds models/onnx/roberta_s7 (needs the trained checkpoint)
cd web; npm ci; npm run build; cd .. # once: builds web/dist
uv run privymed-serve                # http://127.0.0.1:8000
```

- **Frontend development:** run `cd web; npm run dev`. The Vite dev server proxies `/api` to port 8000.
- **Environment variables:**
  - `PRIVYMED_HOST` and `PRIVYMED_PORT` set the address (default 127.0.0.1:8000);
  - `PRIVYMED_THREADS` sets ONNX Runtime threads;
  - `PRIVYMED_WARMUP=0` skips the start-up warm-up.

## API

| Endpoint | Purpose |
|---|---|
| `GET /api/health` | Liveness, and which systems are available or loaded |
| `GET /api/systems` | Systems, redaction modes, text limit, disclaimer |
| `GET /api/examples` | Hand-written synthetic example notes (not from the benchmark) |
| `POST /api/redact` | `{text, system: hybrid\|onnx\|regex, mode: mask\|label\|surrogate, indexed}` returns spans, redacted text, replacement offsets, counts and timings |
| `GET /api/docs` | OpenAPI UI |

- **Offsets** are Python code points into the submitted text. The UI converts them to UTF-16 before slicing (`web/src/offsets.ts`, tested with astral characters).
- **Systems:**
  - `hybrid` (default) is RoBERTa plus rules A/B/C with an **ONNX fp32** backbone. Its dev predictions are identical to the PyTorch hybrid on all 600 documents (`reports/eval/hybrid_v1_dev_backendonnx.json`; E-007/E-009).
  - `onnx` is RoBERTa without rules.
  - `regex` is the rule baseline.
  - No system needs PyTorch at run time.

## Privacy design

- **No text in logs.** Request text and detected values are never logged; the log line per request has counts only. A test checks the logs, including when a detector raises an exception whose message contains the text.
- **No text in errors.** Validation errors return location, type and message only; FastAPI's default handler would echo the input. Unexpected errors return a generic 500, and only the exception class is logged.
- **Size limits:** 20,000 characters per request, and a `Content-Length` guard (413) before the body is read.
- **No caching or storage:** `Cache-Control: no-store` on API responses, and no cookies or browser storage.
- **Headers:** CSP `default-src 'self'` (embedding allowed only from Hugging Face), `nosniff`, `no-referrer`.

## Not implemented / not verified

- No authentication or rate limiting. The app is a single-user demo for synthetic text.
- Accessibility has been checked by reading the code (labels, roles, keyboard shortcut), not with an audit tool.
- Not a certified de-identification tool, and no compliance claim is made.

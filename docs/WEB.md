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

| Variable | Default | Meaning |
|---|---|---|
| `PRIVYMED_HOST` / `PRIVYMED_PORT` | 127.0.0.1 / 8000 | Bind address |
| `PRIVYMED_THREADS` | ONNX Runtime default | Intra-op threads per detection |
| `PRIVYMED_MAX_CONCURRENT` | 2 | Detections running at once; others wait |
| `PRIVYMED_QUEUE_TIMEOUT` | 20 | Seconds to wait for a slot before returning 503 |
| `PRIVYMED_WARMUP` | 1 | Load and warm the model at start-up |

## API

| Endpoint | Purpose |
|---|---|
| `GET /api/health` | Liveness, and which systems are available or loaded |
| `GET /api/systems` | Systems (with their dev results), redaction modes, text limit, disclaimer |
| `GET /api/examples` | Hand-written synthetic example notes (not from the benchmark) |
| `POST /api/redact` | `{text, system: hybrid\|onnx\|regex, mode: mask\|label\|surrogate, indexed}` returns spans, redacted text, replacement offsets, counts and timings |
| `GET /api/openapi.json` | API schema (the Swagger UI is disabled because it loads third-party scripts) |

- **Offsets** are Python code points into the submitted text. The UI converts them to UTF-16 before slicing (`web/src/offsets.ts`, tested with astral characters).
- **Systems:**
  - `hybrid` (default) is RoBERTa plus rules A/B/C on an ONNX fp32 backbone. Its dev predictions are identical to the PyTorch hybrid on all 600 documents (E-010).
  - `onnx` is RoBERTa without rules. It shares the hybrid's ONNX session, so one model is in memory.
  - `regex` is the rule baseline.
  - No system needs PyTorch at run time.

## Privacy and robustness design

- **Exception firewall.** `PrivacyGuard`, a pure ASGI middleware, wraps the application. Every exception is caught, only its class name is logged, and the client gets a generic 500. Without it, uvicorn logs full tracebacks, whose messages can contain request text; the independent review reproduced exactly that. A test runs a real uvicorn server in-process and checks every log record, and it fails if the guard is removed.
- **No text in logs or errors.**
  - The access log is written by the guard: method, path without query string, status and duration (uvicorn's own access log is off).
  - The per-request log line has counts only.
  - Validation errors return location, type and message only; FastAPI's default handler would echo the input. Lone surrogates are rejected with 422 before processing.
- **Size limits:**
  - 10,000 characters per text;
  - a `Content-Length` check;
  - a byte counter on the incoming body, so chunked uploads cannot bypass the limit (413).
- **Bounded CPU:** at most `PRIVYMED_MAX_CONCURRENT` detections run at once. Others wait up to `PRIVYMED_QUEUE_TIMEOUT` seconds, then get a 503.
- **Headers on every response, errors included:** CSP `default-src 'self'` with no inline script or style, `base-uri 'none'`, `object-src 'none'`, and embedding allowed only from Hugging Face; `nosniff`; `no-referrer`; and `Cache-Control: no-store` on the API.
- **No storage:** no cookies, no browser storage, no third-party requests from the page.

## Not implemented / not verified

- No authentication or rate limiting per client. The app is a demo for synthetic text; concurrency is bounded globally.
- Accessibility follows WAI-ARIA patterns (labelled controls, radio and tab groups with arrow keys, screen-reader text for entity types). It has not been checked with an audit tool or a screen reader.
- Not a certified de-identification tool, and no compliance claim is made.

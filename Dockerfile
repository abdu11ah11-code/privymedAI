# PrivyMed web app image (Milestone 11) — built by a Hugging Face Space (Docker SDK).
# Runtime has no PyTorch: FastAPI + ONNX Runtime + tokenizers only (the `api` group).
# The ONNX models are not baked in; scripts/fetch_model.py downloads them at start-up and
# verifies their SHA-256: model v1.2 from PRIVYMED_MODEL_REPO (required) and, optionally,
# model v2.0 from PRIVYMED_MODEL_V2_REPO (release 1.3.0; set below to the public repo). Without v2.0 the default "hybrid"
# runs model v1.2. Models mounted at models/onnx/<name> are verified and used offline.

# ---- stage 1: build the React UI
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# ---- stage 2: Python runtime
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 \
    UV_NO_CACHE=1 \
    PRIVYMED_HOST=0.0.0.0 \
    PRIVYMED_PORT=7860 \
    PRIVYMED_THREADS=2 \
    PRIVYMED_MAX_CONCURRENT=2 \
    PRIVYMED_SECURE_COOKIES=1 \
    PRIVYMED_REQUIRE_LOGIN=1 \
    PRIVYMED_UPLOADS=0 \
    PRIVYMED_MODEL_V2_REPO=faceabdu11aahh/privymed-openmed-v2-onnx
RUN pip install --no-cache-dir uv==0.13.10 && useradd -m -u 1000 user
WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE NOTICE ./
COPY src ./src
COPY configs ./configs
COPY scripts/fetch_model.py ./scripts/fetch_model.py
RUN uv sync --frozen --no-default-groups --group api
COPY --from=web /web/dist ./web/dist
RUN mkdir -p models/onnx && chown -R user:user /app
USER user
EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=5s --start-period=180s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:7860/api/health', timeout=4)"
CMD ["sh", "-c", "uv run --no-sync python scripts/fetch_model.py && uv run --no-sync privymed-serve"]

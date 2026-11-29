# ONNX export and inference (Milestone 9)

- **Export:** `uv run privymed-onnx-export` writes `models/onnx/<primary checkpoint>/` (git-ignored):
  - `model.fp32.onnx` and `model.int8.onnx`;
  - the tokenizer and config files;
  - `privymed_onnx_record.json` (source-weight hash, versions, windowing, parity).
- **Inference:** `privymed.onnx.runtime.OnnxDetector` (`--system onnx`, params `variant=fp32|int8`, `threads=N`, `batch_size=N`). It runs on the ONNX Runtime CPU provider and needs only `onnxruntime`, `numpy` and `tokenizers`; neither PyTorch nor `transformers` is imported (checked by a test). The detector refuses an export made from weights other than the registry checkpoint's.
- **Shared code:** windowing (512/64, read from the training record) and span decoding are shared with PyTorch (`WindowedTokenClassifier`). `WindowTokenizer` reproduces the Hugging Face tokenizer calls and matches them on all 602 dev windows.
- **int8 is batch-dependent:** dynamic quantisation uses one activation scale per tensor. The detector therefore runs int8 one window per call and rejects a larger batch.
- **Results:** E-009 in `docs/EXPERIMENTS.md`.
  - ONNX fp32 matches PyTorch span for span on all 600 dev documents, is about 1.3× faster on CPU, and uses about 0.5 GB less memory.
  - int8 is 4× smaller and about 2× faster than PyTorch, but leaks 18 vs 13 characters on dev and misses one hospital name.
  - Browser (WebAssembly) int8 inference has a median of about 0.47 s per document on one thread.
- **Re-running the browser probe:** `cd tools/browser_bench && npm ci`, then `uv run python scripts/browser_feasibility.py`.

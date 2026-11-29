# ONNX export and inference (Milestone 9)

- **Export:** `uv run privymed-onnx-export` writes `models/onnx/roberta_s7/` (git-ignored):
  - `model.fp32.onnx` and `model.int8.onnx`;
  - the tokenizer and config files;
  - `privymed_onnx_record.json` (source-weight hash, versions, parity).
- **Inference:** `privymed.onnx.runtime.OnnxDetector` (`--system onnx`, params `variant=fp32|int8`, `threads=N`). It runs on the ONNX Runtime CPU provider and needs no PyTorch.
- **Shared code:** PyTorch and ONNX share tokenisation, 512/64 windowing and span decoding (`privymed.training.inference.WindowedTokenClassifier`), so any difference between them comes from the model graph alone.
- **Results:** E-009 in `docs/EXPERIMENTS.md`.
  - ONNX fp32 matches PyTorch span for span on all 600 dev documents and is about 1.3× faster on CPU.
  - int8 is 4× smaller and about 2× faster than PyTorch, but misses 6 patient names that fp32 catches (20 vs 13 leaked characters on dev), despite a higher F1.
  - Browser (WebAssembly) inference of int8 takes about 0.5 s per document on one thread.
- **Re-running the browser probe:** `cd tools/browser_bench && npm ci`, then `uv run python scripts/browser_feasibility.py`.

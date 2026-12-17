"""Batched vs one-per-call span parity of the hybrid on dev (PKLI plan, Phase 1). Never test.

    uv run --no-sync python scripts/parity_dev.py --device cpu          # bucketing on CPU
    .venv-gpu\\Scripts\\python scripts/parity_dev.py --device cuda      # GPU environment

Runs the shipped hybrid (``roberta_s7`` ONNX fp32 + rules) over every dev document batched
(batch 32, length-bucketed, one call for all documents) on ``--device``, and one note per call
on the CPU (as the web app does), and compares span keys (start, end, label).
Writes reports/eval/scale/parity_dev_<device>[_tok<N>].json: counts only.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--device", choices=["cpu", "cuda"], required=True)
    parser.add_argument("--max-batch-tokens", type=int, help="token cap for the batched run")
    args = parser.parse_args()
    device, tokens = args.device, args.max_batch_tokens
    from privymed.hybrid.fusion import HybridDetector
    from privymed.io import read_documents
    from privymed.onnx.runtime import OnnxDetector

    texts = [d.text for d in read_documents(ROOT / "data/synthetic/v1/dev.jsonl")]

    def hybrid(dev: str, batch: int, cap: int | None = None) -> HybridDetector:
        model = OnnxDetector(ROOT / "models/onnx/roberta_s7", "fp32", batch_size=batch,
                             threads=8, device=dev, max_batch_tokens=cap)  # fmt: skip
        return HybridDetector(backend="onnx", model=model, batch_size=batch)

    batched_det = hybrid(device, 32, tokens)
    provider = batched_det.model.runner.session.get_providers()[0]
    if device == "cuda" and provider != "CUDAExecutionProvider":
        raise SystemExit("CUDA is not available here: run this in the GPU environment")
    batched = [[s.key for s in doc] for doc in batched_det.detect_batch(texts)]
    cpu_det = hybrid("cpu", 1)
    cpu = [[s.key for s in cpu_det.detect(t)] for t in texts]
    differing = [i for i, (a, b) in enumerate(zip(batched, cpu, strict=True)) if a != b]
    only_batched = sum(len(set(batched[i]) - set(cpu[i])) for i in differing)
    only_cpu = sum(len(set(cpu[i]) - set(batched[i])) for i in differing)
    report = {
        "split": "dev",
        "documents": len(texts),
        "spans_cpu": sum(map(len, cpu)),
        "spans_batched": sum(map(len, batched)),
        "documents_differing": len(differing),
        "spans_only_batched": only_batched,
        "spans_only_cpu": only_cpu,
        "batched": f"{provider}, batch 32, length-bucketed, one call for all documents",
        "max_batch_tokens": tokens,
        "cpu": "CPUExecutionProvider, one note per call",
        "python": sys.version.split()[0],
    }
    suffix = f"_tok{tokens}" if tokens else ""
    out = ROOT / f"reports/eval/scale/parity_dev_{device}{suffix}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

"""ONNX Runtime token classifier as a PrivyMed detector (Milestone 9).

Shares tokenisation, windowing and span decoding with the PyTorch runner
(``WindowedTokenClassifier``); only the forward pass differs. Needs ``onnxruntime``,
``numpy`` and a Hugging Face tokenizer — not PyTorch.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from privymed.config import find_repo_root
from privymed.detectors.base import Detector
from privymed.schema import Span
from privymed.training.inference import WindowedTokenClassifier

DEFAULT_DIR = Path("models/onnx/roberta_s7")
VARIANTS = ("fp32", "int8")


class OnnxTokenClassifier(WindowedTokenClassifier):
    def __init__(self, session: Any, tokenizer: Any, **kwargs: Any) -> None:
        super().__init__(tokenizer, **kwargs)
        self.session = session

    def _scores(
        self, input_ids: np.ndarray, attention_mask: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        logits = self.session.run(
            ["logits"], {"input_ids": input_ids, "attention_mask": attention_mask}
        )[0].astype(np.float32)
        logits -= logits.max(axis=-1, keepdims=True)  # stable softmax
        probs = np.exp(logits)
        probs /= probs.sum(axis=-1, keepdims=True)
        return probs.max(axis=-1), probs.argmax(axis=-1)


class OnnxDetector(Detector):
    """``variant``: "fp32" (exported graph) or "int8" (dynamic quantisation). CPU only."""

    name = "onnx"
    prefers_batch = True

    def __init__(
        self,
        model_dir: Path | str = DEFAULT_DIR,
        variant: str = "int8",
        threads: int | None = None,
        batch_size: int = 32,
    ) -> None:
        if variant not in VARIANTS:
            raise ValueError(f"variant must be one of {VARIANTS}, got {variant!r}")
        path = Path(model_dir)
        self.model_dir = path if path.is_absolute() else find_repo_root() / path
        self.variant = variant
        self.threads = threads
        self.batch_size = batch_size
        self._runner: OnnxTokenClassifier | None = None
        self._lock = threading.Lock()

    @property
    def model_path(self) -> Path:
        return self.model_dir / f"model.{self.variant}.onnx"

    @property
    def runner(self) -> OnnxTokenClassifier:
        if self._runner is None:
            with self._lock:
                if self._runner is None:
                    self._runner = self._load()
        return self._runner

    def _load(self) -> OnnxTokenClassifier:
        import onnxruntime as ort
        from transformers import AutoTokenizer

        if not self.model_path.is_file():
            raise FileNotFoundError(
                f"no ONNX model at {self.model_path} (run privymed-onnx-export)"
            )
        opts = ort.SessionOptions()
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        if self.threads:
            opts.intra_op_num_threads = self.threads
            opts.inter_op_num_threads = 1
        session = ort.InferenceSession(
            str(self.model_path), opts, providers=["CPUExecutionProvider"]
        )
        tokenizer = AutoTokenizer.from_pretrained(self.model_dir, use_fast=True)
        cfg = self._train_record().get("config", {})
        return OnnxTokenClassifier(
            session,
            tokenizer,
            max_length=int(cfg.get("max_length", 512)),
            stride=int(cfg.get("stride", 64)),
            batch_size=self.batch_size,
            source=self.name,
        )

    def _train_record(self) -> dict[str, Any]:
        path = self.model_dir / "privymed_train_record.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}

    def config(self) -> dict[str, Any]:
        import onnxruntime as ort

        record_path = self.model_dir / "privymed_onnx_record.json"
        record = (
            json.loads(record_path.read_text(encoding="utf-8")) if record_path.is_file() else {}
        )
        return {
            "model": self.model_path.as_posix(),
            "variant": self.variant,
            "file_sha256": record.get("files", {}).get(self.model_path.name, {}).get("sha256"),
            "source_weights_sha256": record.get("source_weights_sha256"),
            "onnxruntime": ort.__version__,
            "provider": "CPUExecutionProvider",
            "threads": self.threads,
            "batch_size": self.runner.batch_size,
        }

    def _detect(self, text: str) -> list[Span]:
        return list(self.runner.predict([text])[0])

    def detect_batch(self, texts: Sequence[str]) -> list[list[Span]]:
        from privymed.schema import span_sort_key, validate_spans_against_text

        out = []
        for text, spans in zip(texts, self.runner.predict(list(texts)), strict=True):
            validate_spans_against_text(text, spans)
            out.append(sorted(spans, key=span_sort_key))
        return out

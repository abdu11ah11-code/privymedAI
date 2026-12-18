"""ONNX Runtime token classifier as a PrivyMed detector (Milestone 9).

Shares windowing and span decoding with the PyTorch runner (``WindowedTokenClassifier``);
only the forward pass and the tokenizer wrapper differ. Dependencies: ``onnxruntime``,
``numpy`` and ``tokenizers`` — **not** PyTorch or ``transformers`` (importing
``transformers`` loads PyTorch when it is installed: review M9-I4). ``WindowTokenizer``
reproduces the two Hugging Face tokenizer calls the runner makes; it is checked against
``transformers`` on every dev document (``tests/test_onnx.py``).

Batch dependence (review M9-C1): int8 dynamic quantisation computes one activation scale
per tensor, so a window's predictions depend on what else is in its batch (padding and
other documents). The int8 variant therefore always runs one window per call; fp32 is
batch-invariant (600/600 dev documents identical at batch 1 and 32).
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
from privymed.logging_utils import get_logger
from privymed.schema import Span
from privymed.training.inference import WindowedTokenClassifier

log = get_logger(__name__)

VARIANTS = ("fp32", "int8")
DEVICES = ("cpu", "cuda")
BATCH_INVARIANT = {"fp32": True, "int8": False}


def default_model_dir() -> Path:
    """``models/onnx/<primary checkpoint name>`` from configs/selected_models.yaml."""
    from privymed.detectors.transformer import selected_checkpoint

    return Path("models/onnx") / selected_checkpoint("primary").name


class WindowTokenizer:
    """``tokenizers``-only stand-in for the two Hugging Face fast-tokenizer calls used by
    ``WindowedTokenClassifier``: windowed encoding with overflow, and right padding."""

    def __init__(self, model_dir: Path) -> None:
        from tokenizers import Tokenizer

        self._tok = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        cfg_path = model_dir / "tokenizer_config.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.is_file() else {}
        pad = cfg.get("pad_token", "<pad>")
        pad = pad.get("content", "<pad>") if isinstance(pad, dict) else pad
        pad_id = self._tok.token_to_id(pad)
        if pad_id is None:
            raise ValueError(f"pad token {pad!r} not in tokenizer vocabulary")
        self.pad_token_id = int(pad_id)
        self._tok.no_padding()
        self._settings: tuple[int, int] | None = None

    def configure(self, max_length: int, stride: int) -> None:
        """Set windowing once, before concurrent use (review M10-M6: changing truncation
        while another thread is encoding is a race in the Rust tokenizer)."""
        self._tok.enable_truncation(max_length=max_length, stride=stride)
        self._settings = (max_length, stride)

    def __call__(
        self,
        texts: list[str],
        *,
        truncation: bool,
        max_length: int,
        stride: int,
        return_overflowing_tokens: bool,
        return_offsets_mapping: bool,
    ) -> dict[str, list[Any]]:
        if not (truncation and return_overflowing_tokens and return_offsets_mapping):
            raise ValueError("WindowTokenizer supports only the windowed call")
        if self._settings != (max_length, stride):
            self.configure(max_length, stride)
        out: dict[str, list[Any]] = {
            "input_ids": [], "attention_mask": [], "offset_mapping": [],
            "overflow_to_sample_mapping": [],
        }  # fmt: skip
        for i, enc in enumerate(self._tok.encode_batch(texts)):
            for e in [enc, *enc.overflowing]:  # same flattening as transformers
                out["input_ids"].append(list(e.ids))
                out["attention_mask"].append(list(e.attention_mask))
                out["offset_mapping"].append([tuple(o) for o in e.offsets])
                out["overflow_to_sample_mapping"].append(i)
        return out

    def pad(self, batch: dict[str, list[list[int]]], return_tensors: str) -> dict[str, np.ndarray]:
        """Right-pad a batch of windows to its longest row, as int64 numpy arrays."""
        if return_tensors != "np":
            raise ValueError("WindowTokenizer pads to numpy only")
        width = max(len(ids) for ids in batch["input_ids"])
        ids = np.full((len(batch["input_ids"]), width), self.pad_token_id, dtype=np.int64)
        mask = np.zeros_like(ids)
        for r, (row, m) in enumerate(zip(batch["input_ids"], batch["attention_mask"], strict=True)):
            ids[r, : len(row)] = row
            mask[r, : len(m)] = m
        return {"input_ids": ids, "attention_mask": mask}


class OnnxTokenClassifier(WindowedTokenClassifier):
    """Windowed token classifier that scores batches with an ONNX Runtime session."""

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
    """``variant``: "fp32" (exported graph) or "int8" (dynamic quantisation).

    ``batch_size`` defaults to 32 for fp32 and is fixed at 1 for int8 (see module docstring).
    ``device``: "cpu" (default; the web app) or "cuda" (PKLI Phase 1, batch jobs). "cuda"
    needs the separate GPU environment (``scripts/setup_gpu_env.ps1``); without a usable
    CUDA provider it warns and runs on the CPU.
    """

    name = "onnx"
    prefers_batch = True

    def __init__(
        self,
        model_dir: Path | str | None = None,
        variant: str = "fp32",
        threads: int | None = None,
        batch_size: int | None = None,
        device: str = "cpu",
        max_batch_tokens: int | None = None,
    ) -> None:
        if variant not in VARIANTS:
            raise ValueError(f"variant must be one of {VARIANTS}, got {variant!r}")
        if device not in DEVICES:
            raise ValueError(f"device must be one of {DEVICES}, got {device!r}")
        if batch_size is None:
            batch_size = 32 if BATCH_INVARIANT[variant] else 1
        if batch_size != 1 and not BATCH_INVARIANT[variant]:
            raise ValueError(f"{variant} predictions depend on batch composition: use batch 1")
        path = Path(model_dir) if model_dir is not None else default_model_dir()
        self.model_dir = path if path.is_absolute() else find_repo_root() / path
        self.variant = variant
        self.threads = threads
        self.batch_size = batch_size
        self.device = device
        self.max_batch_tokens = max_batch_tokens
        self._runner: OnnxTokenClassifier | None = None
        self._lock = threading.Lock()

    @property
    def model_path(self) -> Path:
        """The ``model.<variant>.onnx`` file inside ``model_dir``."""
        return self.model_dir / f"model.{self.variant}.onnx"

    @property
    def runner(self) -> OnnxTokenClassifier:
        """The loaded classifier, created once on first use (thread-safe)."""
        if self._runner is None:
            with self._lock:
                if self._runner is None:
                    self._runner = self._load()
        return self._runner

    def _load(self) -> OnnxTokenClassifier:
        import onnxruntime as ort

        if not self.model_path.is_file():
            raise FileNotFoundError(
                f"no ONNX model at {self.model_path} (run privymed-onnx-export)"
            )
        self._check_source_weights()
        opts = ort.SessionOptions()
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        if self.threads:
            opts.intra_op_num_threads = self.threads
            opts.inter_op_num_threads = 1
        session = ort.InferenceSession(str(self.model_path), opts, providers=self._providers(ort))
        if self.device == "cuda" and session.get_providers()[0] != "CUDAExecutionProvider":
            log.warning("CUDA could not be used by ONNX Runtime: running on the CPU instead")
        window = self.windowing()
        tokenizer = WindowTokenizer(self.model_dir)
        tokenizer.configure(window["max_length"], window["stride"])
        return OnnxTokenClassifier(
            session,
            tokenizer,
            max_length=window["max_length"],
            stride=window["stride"],
            batch_size=self.batch_size,
            max_batch_tokens=self.max_batch_tokens,
            source=self.name,
        )

    def _providers(self, ort: Any) -> list[str]:
        if self.device == "cpu":
            return ["CPUExecutionProvider"]
        if "CUDAExecutionProvider" not in ort.get_available_providers():
            log.warning(
                "--device cuda: this environment has the CPU build of ONNX Runtime; running on "
                "the CPU. Set up the GPU environment with scripts/setup_gpu_env.ps1"
            )
            return ["CPUExecutionProvider"]
        if hasattr(ort, "preload_dlls"):
            ort.preload_dlls()  # CUDA / cuDNN DLLs from the nvidia-* wheels, if installed
        return ["CUDAExecutionProvider", "CPUExecutionProvider"]

    def windowing(self) -> dict[str, int]:
        """Window ``max_length`` and ``stride`` from the training record (512/64 if absent)."""
        cfg = self._json("privymed_train_record.json").get("config", {})
        return {"max_length": int(cfg.get("max_length", 512)), "stride": int(cfg.get("stride", 64))}

    def _check_source_weights(self) -> None:
        """Review M9-M1: refuse a stale export when the source checkpoint is present."""
        from privymed.detectors.transformer import weights_sha256

        record = self._json("privymed_onnx_record.json")
        source = record.get("source_checkpoint")
        if not source:
            return
        ckpt = find_repo_root() / source
        if ckpt.is_dir():
            current = weights_sha256(ckpt)
            if current is not None and current != record.get("source_weights_sha256"):
                raise RuntimeError(f"{self.model_dir} was exported from different weights")

    def _json(self, name: str) -> dict[str, Any]:
        path = self.model_dir / name
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}

    def config(self) -> dict[str, Any]:
        import onnxruntime as ort

        record = self._json("privymed_onnx_record.json")
        return {
            "model": self.model_path.as_posix(),
            "variant": self.variant,
            "file_sha256": record.get("files", {}).get(self.model_path.name, {}).get("sha256"),
            "source_weights_sha256": record.get("source_weights_sha256"),
            "onnxruntime": ort.__version__,
            "provider": "CPUExecutionProvider" if self.device == "cpu" else "CUDA (requested)",
            "intra_op_threads": self.threads or "onnxruntime default (physical cores)",
            "batch_size": self.batch_size,
            "batch_invariant": BATCH_INVARIANT[self.variant],
            **self.windowing(),
        }

    def _detect(self, text: str) -> list[Span]:
        return list(self.runner.predict([text])[0])

    def detect_batch(self, texts: Sequence[str]) -> list[list[Span]]:
        """Detect spans in several texts at once; each result is bounds-checked and sorted."""
        from privymed.schema import span_sort_key, validate_spans_against_text

        out = []
        for text, spans in zip(texts, self.runner.predict(list(texts)), strict=True):
            validate_spans_against_text(text, spans)
            out.append(sorted(spans, key=span_sort_key))
        return out

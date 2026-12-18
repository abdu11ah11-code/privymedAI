"""Run a token-classification model over documents and return character spans.

Long documents are split into overlapping windows (``max_length`` / ``stride``).
A token that appears in several windows keeps the prediction from the window in
which it sits farthest from a window edge, i.e. with the most context on both
sides. Merged per-token predictions are then decoded into spans.

``WindowedTokenClassifier`` holds everything except the model's forward pass, so the
PyTorch runner and the ONNX Runtime runner (Milestone 9) share identical tokenisation,
windowing and decoding; a difference in their outputs can only come from the model
itself. This module does not import torch at module level, so the ONNX path can run in
an environment without PyTorch.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from privymed.schema import Span
from privymed.training.alignment import IGNORE, Offset, clean_offsets, labels_to_spans


@dataclass(frozen=True)
class TokenPrediction:
    """Model output for one token of one window, keyed by its character offsets."""

    offset: Offset
    label_id: int
    prob: float
    edge_distance: int  # tokens to the nearest window edge (higher = more context)


def merge_windows(windows: Sequence[Sequence[TokenPrediction]]) -> list[TokenPrediction]:
    """Combine overlapping windows: per character offset keep the most-centred prediction."""
    best: dict[Offset, TokenPrediction] = {}
    for window in windows:
        for tp in window:
            cur = best.get(tp.offset)
            if cur is None or tp.edge_distance > cur.edge_distance:
                best[tp.offset] = tp
    return [best[o] for o in sorted(best)]


class WindowedTokenClassifier(ABC):
    """Tokenise, window, batch, call ``_scores``, merge windows, decode spans."""

    def __init__(
        self,
        tokenizer: Any,
        max_length: int = 512,
        stride: int = 64,
        batch_size: int = 32,
        source: str = "transformer",
        max_batch_tokens: int | None = None,
    ) -> None:
        self.tokenizer = tokenizer
        self.max_length = max_length
        self.stride = stride
        self.batch_size = batch_size
        self.source = source
        # Optional cap on padded tokens per model call (windows x longest window), so a batch
        # of long windows is cut smaller than ``batch_size`` (PKLI Phase 1). None: no cap.
        self.max_batch_tokens = max_batch_tokens

    @abstractmethod
    def _scores(
        self, input_ids: np.ndarray, attention_mask: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        """Per-token (max softmax probability, argmax label id), both shaped [batch, seq]."""

    def _batches(self, by_length: list[int], lengths: list[int]) -> list[list[int]]:
        """Cut windows (sorted by length) into batches of at most ``batch_size`` windows and,
        if set, at most ``max_batch_tokens`` padded tokens (a lone window always fits)."""
        batches: list[list[int]] = []
        cur: list[int] = []
        for i in by_length:  # ascending length: the newest window is the longest
            too_many = len(cur) == self.batch_size
            budget = self.max_batch_tokens
            too_big = bool(cur) and budget is not None and (len(cur) + 1) * lengths[i] > budget
            if too_many or too_big:
                batches.append(cur)
                cur = []
            cur.append(i)
        if cur:
            batches.append(cur)
        return batches

    def predict(self, texts: Sequence[str]) -> list[list[Span]]:
        """Return predicted spans for each text, in input order.

        Long texts are split into overlapping windows of ``max_length`` tokens
        (``stride`` tokens shared) and merged back with :func:`merge_windows`.
        """
        enc = self.tokenizer(
            list(texts),
            truncation=True,
            max_length=self.max_length,
            stride=self.stride,
            return_overflowing_tokens=True,
            return_offsets_mapping=True,
        )
        owners: list[int] = list(enc["overflow_to_sample_mapping"])
        n = len(owners)
        # Length bucketing (PKLI Phase 1): batch windows of similar token length, so a batch
        # is padded to little more than its own length. Windows are put back in their
        # original order before merging, so the output does not depend on the bucketing.
        by_length = sorted(range(n), key=lambda i: len(enc["input_ids"][i]))
        windows: list[list[TokenPrediction]] = [[] for _ in range(n)]
        for idx in self._batches(by_length, [len(ids) for ids in enc["input_ids"]]):
            batch = self.tokenizer.pad(
                {"input_ids": [enc["input_ids"][i] for i in idx],
                 "attention_mask": [enc["attention_mask"][i] for i in idx]},
                return_tensors="np",
            )  # fmt: skip
            conf, label_ids = self._scores(
                batch["input_ids"].astype(np.int64), batch["attention_mask"].astype(np.int64)
            )
            for row, i in enumerate(idx):
                doc = owners[i]
                offsets = clean_offsets(texts[doc], [tuple(o) for o in enc["offset_mapping"][i]])
                length = len(offsets)
                windows[i] = [
                    TokenPrediction(
                        offset=off,
                        label_id=int(label_ids[row, t]),
                        prob=float(conf[row, t]),
                        edge_distance=min(t, length - 1 - t),
                    )
                    for t, off in enumerate(offsets)
                    if off[0] != off[1]
                ]
        per_doc: list[list[list[TokenPrediction]]] = [[] for _ in texts]
        for i in range(n):
            per_doc[owners[i]].append(windows[i])
        out = []
        for text, doc_windows in zip(texts, per_doc, strict=True):
            merged = merge_windows(doc_windows)
            out.append(
                labels_to_spans(
                    [m.offset for m in merged],
                    [m.label_id for m in merged],
                    [m.prob for m in merged],
                    source=self.source,
                    text=text,
                )
            )
        return out


class TokenClassifierRunner(WindowedTokenClassifier):
    """Batched, windowed inference for a Hugging Face (PyTorch) token-classification model."""

    def __init__(
        self,
        model: Any,
        tokenizer: Any,
        device: Any,
        max_length: int = 512,
        stride: int = 64,
        batch_size: int = 32,
        source: str = "transformer",
    ) -> None:
        super().__init__(tokenizer, max_length, stride, batch_size, source)
        self.model = model
        self.device = device

    def _scores(
        self, input_ids: np.ndarray, attention_mask: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        import torch

        self.model.eval()
        with torch.inference_mode():
            batch = {
                "input_ids": torch.from_numpy(input_ids).to(self.device),
                "attention_mask": torch.from_numpy(attention_mask).to(self.device),
            }
            # fp32 inference: under bf16, batch packing changed predictions with document order
            # and batch size (review M4-2: 2 dev docs differ); fp32 gave 0 differences.
            logits = self.model(**batch).logits
            probs = torch.softmax(logits.float(), dim=-1)
            conf, label_ids = probs.max(dim=-1)
        return conf.cpu().numpy(), label_ids.cpu().numpy()


__all__ = [
    "IGNORE",
    "TokenClassifierRunner",
    "TokenPrediction",
    "WindowedTokenClassifier",
    "merge_windows",
]

"""Length-bucketed batching in WindowedTokenClassifier (PKLI Phase 1). No model needed.

A whitespace "tokenizer" and a fake scorer: capitalised words are B-PATIENT. The scorer
records each batch's padded width, so the test can check that batches are cut from windows
sorted by length, and that spans do not depend on batch size or on bucketing."""

from __future__ import annotations

import re
from typing import Any

import numpy as np

from privymed.training.alignment import LABEL2ID
from privymed.training.inference import WindowedTokenClassifier

CAP = 1  # token id for a capitalised word
B_PATIENT = LABEL2ID["B-PATIENT"]


class WordTokenizer:
    def __call__(self, texts: list[str], **_kw: Any) -> dict[str, list[Any]]:
        out: dict[str, list[Any]] = {
            "input_ids": [], "attention_mask": [], "offset_mapping": [],
            "overflow_to_sample_mapping": [],
        }  # fmt: skip
        for i, text in enumerate(texts):
            words = list(re.finditer(r"\S+", text))
            out["input_ids"].append([CAP if w.group()[0].isupper() else 2 for w in words])
            out["attention_mask"].append([1] * len(words))
            out["offset_mapping"].append([w.span() for w in words])
            out["overflow_to_sample_mapping"].append(i)
        return out

    def pad(self, batch: dict[str, list[list[int]]], return_tensors: str) -> dict[str, Any]:
        width = max(len(r) for r in batch["input_ids"])
        ids = np.zeros((len(batch["input_ids"]), width), np.int64)
        mask = np.zeros_like(ids)
        for r, row in enumerate(batch["input_ids"]):
            ids[r, : len(row)] = row
            mask[r, : len(row)] = 1
        return {"input_ids": ids, "attention_mask": mask}


class FakeClassifier(WindowedTokenClassifier):
    def __init__(self, batch_size: int) -> None:
        super().__init__(WordTokenizer(), batch_size=batch_size, source="fake")
        self.widths: list[int] = []

    def _scores(self, input_ids: np.ndarray, attention_mask: np.ndarray) -> tuple[Any, Any]:
        self.widths.append(input_ids.shape[1])
        labels = np.where(input_ids == CAP, B_PATIENT, LABEL2ID["O"])
        return np.full(input_ids.shape, 0.9), labels


TEXTS = [
    "pt seen by Amina today",
    "a b c d e f g h i j k l m Bilal n o p",
    "Sara",
    "follow up in two weeks with Dr Kamran and Nadia at the clinic",
    "no names here",
    "Hina x",
]


def keys(result: list[list[Any]]) -> list[list[tuple[int, int, str]]]:
    return [[s.key for s in doc] for doc in result]


def test_spans_do_not_depend_on_batch_size() -> None:
    one = keys(FakeClassifier(1).predict(TEXTS))
    for bs in (2, 3, 32):
        assert keys(FakeClassifier(bs).predict(TEXTS)) == one
    assert one[2] == [(0, 4, "PATIENT")]  # output stays in input order


def test_batches_are_cut_from_windows_sorted_by_length() -> None:
    clf = FakeClassifier(2)
    clf.predict(TEXTS)
    lengths = sorted(len(t.split()) for t in TEXTS)
    assert clf.widths == [max(lengths[i : i + 2]) for i in range(0, len(lengths), 2)]


def test_token_budget_cuts_long_batches_smaller() -> None:
    clf = FakeClassifier(4)
    clf.max_batch_tokens = 20
    result = keys(clf.predict(TEXTS))
    assert result == keys(FakeClassifier(1).predict(TEXTS))
    lengths = sorted(len(t.split()) for t in TEXTS)
    assert lengths == [1, 2, 3, 5, 13, 17]
    # 4 short windows fit (4 x 5 = 20 <= 20); 13 and 17 would pad past 20, so one each
    assert clf.widths == [5, 13, 17]

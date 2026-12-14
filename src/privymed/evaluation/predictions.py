"""Persist and reload system predictions (dev analysis; git-ignored, regenerable).

Predictions are written by ``privymed-eval`` to ``reports/eval/preds/<run>.jsonl``, one line
per document: ``{"doc_id": ..., "spans": [{"start", "end", "label", "score", "source"}]}``.
Only offsets and labels are stored, no document text (CLAUDE.md rule 4 spirit).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from privymed.schema import Document, Span

PREDS_DIR = "reports/eval/preds"


def run_name(system: str, version: str, split: str, params: Mapping[str, float | str]) -> str:
    """Canonical name shared by a report and its predictions file."""
    suffix = "".join(
        f"_{k}{v:g}"
        if isinstance(v, float)
        else (f"_{Path(str(v)).name}" if k == "checkpoint" else f"_{k}{v}")
        for k, v in sorted(params.items())
    )
    return f"{system}_{version}_{split}{suffix}"


def write_predictions(path: Path, predictions: Mapping[str, Sequence[Span]]) -> None:
    """Write predictions as JSONL, one document per line, creating parent folders.

    Spans keep offsets, label, score and source; no document text is written.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        json.dumps(
            {"doc_id": doc_id, "spans": [s.model_dump(mode="json", exclude={"fmt"}) for s in spans]}
        )
        for doc_id, spans in predictions.items()
    ]
    path.write_text("".join(line + "\n" for line in lines), encoding="utf-8", newline="\n")


def read_predictions(path: Path) -> dict[str, list[Span]]:
    """Load a file written by :func:`write_predictions`, keyed by ``doc_id``.

    Blank lines are skipped; every span is re-validated through :class:`Span`.
    """
    out: dict[str, list[Span]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            out[row["doc_id"]] = [Span.model_validate(s) for s in row["spans"]]
    return out


def llm_predictions_from_raw(raw_path: Path, docs: Sequence[Document]) -> dict[str, list[Span]]:
    """Rebuild LLM predictions from saved raw responses with the current mapping rules.

    Lets error analysis use an LLM run without repeating it (~50 min on dev). A document
    whose response failed to parse gets no spans, exactly as in the detector.
    """
    from privymed.llm.mapping import map_mentions, parse_response

    by_id = {d.doc_id: d for d in docs}
    out: dict[str, list[Span]] = {}
    for line in raw_path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        doc = by_id[row["doc_id"]]
        mentions = parse_response(row["response"])
        spans, _ = map_mentions(doc.text, mentions or [], source="llm")
        out[doc.doc_id] = spans
    return out

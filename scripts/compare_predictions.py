"""Compare two saved prediction runs document by document (dev only).

Usage::

    uv run python scripts/compare_predictions.py hybrid_v1_dev hybrid_v1_dev_backendonnx

Reads reports/eval/preds/<run>.jsonl for both runs (written by ``privymed-eval``) and
reports how many documents have identical (start, end, label) span sets, plus the spans
only one run has. Writes reports/eval/compare_<a>__<b>.json with the git state. Counts
only — no text.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    from privymed.evaluation.predictions import read_predictions
    from privymed.evaluation.runner import _git_state

    parser = argparse.ArgumentParser()
    parser.add_argument("a")
    parser.add_argument("b")
    args = parser.parse_args()
    preds = ROOT / "reports/eval/preds"
    a = read_predictions(preds / f"{args.a}.jsonl")
    b = read_predictions(preds / f"{args.b}.jsonl")
    if set(a) != set(b):
        raise SystemExit("the two runs cover different documents")
    identical = only_a = only_b = 0
    for doc_id in a:
        ka = {s.key for s in a[doc_id]}
        kb = {s.key for s in b[doc_id]}
        identical += ka == kb
        only_a += len(ka - kb)
        only_b += len(kb - ka)
    report = {
        "a": args.a,
        "b": args.b,
        "docs": len(a),
        "identical_docs": identical,
        "spans_only_a": only_a,
        "spans_only_b": only_b,
        "git": _git_state(ROOT),
    }
    out = ROOT / "reports/eval" / f"compare_{args.a}__{args.b}.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()

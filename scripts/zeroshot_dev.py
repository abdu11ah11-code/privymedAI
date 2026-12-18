"""Zero-shot helper baseline on v2 dev (PKLI P3): OpenAI Privacy Filter, no fine-tuning.

    uv run --no-sync python scripts/zeroshot_dev.py

Privacy Filter has 8 coarse categories, not our 19 types, so its strict per-type scores are
not comparable with the fine-tuned candidates. Its categories are mapped to the nearest v2
type (below) and the report gives (a) missed gold identifier characters, which does not
depend on labels, and (b) overlap-mode micro scores ignoring the label ("overlap"). Dev only;
the held-out eval-v2 set is not opened by this script.

Writes reports/eval/v2/zeroshot_privacy_filter_v2_dev.json (counts only, no text).
"""

from __future__ import annotations

import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL = "openai/privacy-filter"
# Privacy Filter category -> nearest v2 type (person cannot be split into PATIENT / STAFF).
LABEL_MAP = {
    "private_person": "PATIENT",
    "private_address": "ADDRESS",
    "private_email": "EMAIL",
    "private_phone": "PHONE",
    "private_url": "WEB",
    "private_date": "DATE",
    "account_number": "FINANCIAL",
    "secret": "ID",
}


def main() -> None:
    import torch
    from transformers import pipeline

    from privymed.evaluation.metrics import evaluate
    from privymed.io import read_documents
    from privymed.schema import EntityType, Span, validate_spans_against_text

    docs = read_documents(ROOT / "data/synthetic/v2/dev.jsonl")
    clf = pipeline(
        "token-classification",
        model=MODEL,
        aggregation_strategy="simple",
        device=0 if torch.cuda.is_available() else -1,
        dtype=torch.bfloat16 if torch.cuda.is_available() else torch.float32,
    )
    preds: dict[str, list[Span]] = {}
    unmapped: dict[str, int] = {}
    t0 = time.perf_counter()
    for d in docs:
        spans = []
        for e in clf(d.text):
            group = str(e["entity_group"]).split("-")[-1]
            label = LABEL_MAP.get(group)
            if label is None:
                unmapped[group] = unmapped.get(group, 0) + 1
                continue
            start, end = int(e["start"]), int(e["end"])
            while start < end and d.text[start].isspace():
                start += 1
            while end > start and d.text[end - 1].isspace():
                end -= 1
            if end > start:
                spans.append(Span(start=start, end=end, label=EntityType(label), source="pf"))
        validate_spans_against_text(d.text, spans)
        preds[d.doc_id] = spans
    seconds = time.perf_counter() - t0
    result = evaluate(docs, preds)
    summary = result.summary(bootstrap=False)
    report = {
        "system": f"{MODEL} zero-shot, categories mapped to v2 types",
        "label_map": LABEL_MAP,
        "unmapped_entity_groups": unmapped,
        "split": "v2 dev",
        "n_docs": len(docs),
        "seconds": round(seconds, 1),
        "leaked_chars": summary["leaked_chars"],
        "gold_chars": summary["gold_chars"],
        "leak_rate": summary["leak_rate"],
        "overlap_micro": summary["overlap"]["micro"],  # type: ignore[index]
        "strict_micro": summary["strict"]["micro"],  # type: ignore[index]
        "note": "8 coarse categories: strict and per-type scores are not comparable with the "
        "fine-tuned 19-type candidates; leaked_chars is label-independent.",
    }
    out = ROOT / "reports/eval/v2/zeroshot_privacy_filter_v2_dev.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: report[k] for k in ("leaked_chars", "leak_rate", "overlap_micro")}))


if __name__ == "__main__":
    main()

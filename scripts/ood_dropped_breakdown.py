"""Which test-OOD notes the generator dropped, by style and by planted-value format.

Usage: uv run python scripts/ood_dropped_breakdown.py

Recomputes every note's planted values from its seed (``ood.note_plan``; no LLM call) and
compares the kept notes' counts with the draft's ``n_planted`` metadata, so a mismatch stops
the report. Reads only doc ids and metadata from the draft, never note text. Writes counts to
reports/data/ood_v1_dropped.json. Which value made a note fail was not logged by the
generator and cannot be recovered; the report gives the formats each dropped note was asked
to contain.
"""

from __future__ import annotations

import json

from privymed.config import find_repo_root
from privymed.data_generation import ood
from privymed.data_generation.dataset import sha256_file

DRAFT = "data/synthetic/ood_v1/draft.jsonl"
RECORD = "data/synthetic/ood_v1/draft.record.json"
OUT = "reports/data/ood_v1_dropped.json"


def main() -> None:
    root = find_repo_root()
    record = json.loads((root / RECORD).read_text(encoding="utf-8"))
    if sha256_file(root / DRAFT) != record["draft_sha256"]:
        raise SystemExit("draft does not match its generation record")
    kept: dict[str, int] = {}
    for line in (root / DRAFT).read_text(encoding="utf-8").splitlines():
        if line.strip():
            doc = json.loads(line)
            kept[doc["doc_id"]] = int(doc["metadata"]["n_planted"])
    report = {
        "draft_sha256": record["draft_sha256"],
        "prompt_version": record["prompt_version"],
        **ood.dropped_breakdown(record["config"], kept),
    }
    (root / OUT).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: v for k, v in report.items() if k != "per_style"}, indent=1))


if __name__ == "__main__":
    main()

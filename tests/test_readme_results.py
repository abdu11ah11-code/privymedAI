"""Every number in the README's final-results table must come from the M8 report (rule 1)."""

from __future__ import annotations

import json
import re

import pytest

from privymed.config import find_repo_root

ROOT = find_repo_root()
REPORT = ROOT / "reports/eval/final/m8_final.json"
ROWS = {
    "Regex rules": "regex",
    "Microsoft Presidio": "presidio",
    "RoBERTa-base (fine-tuned)": "roberta",
    "DeBERTa-v3-base (fine-tuned)": "deberta",
    "Qwen 3.5 4B, local LLM (few-shot)": "llm",
    "Hybrid: RoBERTa + 3 rules": "hybrid",
}


def _cell(f1: float, ci: list[float]) -> str:
    return f"{f1:.4f} [{ci[0]:.4f}, {ci[1]:.4f}]"


@pytest.mark.skipif(not REPORT.is_file(), reason="final report absent")
@pytest.mark.parametrize("label", sorted(ROWS))
def test_readme_results_row_matches_the_report(label: str) -> None:
    sys = json.loads(REPORT.read_text(encoding="utf-8"))["systems"][ROWS[label]]
    cells = []
    for key in ("id", "ood"):
        strict = sys[key]["metrics"]["strict"]
        cells.append(_cell(strict["micro"]["f1"], strict["ci95"]["f1"]))
    ood = sys["ood"]["metrics"]
    missed = f"{100 * ood['leaked_chars'] / ood['gold_chars']:.1f}%"
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    row = next(
        line for line in readme.splitlines() if re.sub(r"\*", "", line).startswith(f"| {label} |")
    )
    assert [c.strip() for c in re.sub(r"\*", "", row).split("|")[2:5]] == [*cells, missed]

"""Every final-result number on the landing page must come from the M8 report (rule 1)."""

from __future__ import annotations

import json
import re
from typing import Any

import pytest

from privymed.config import find_repo_root

ROOT = find_repo_root()
REPORT = ROOT / "reports/eval/final/m8_final.json"
LANDING = ROOT / "web/src/Landing.tsx"


def _f1(system: dict[str, Any], split: str) -> float:
    return float(system[split]["metrics"]["strict"]["micro"]["f1"])


@pytest.mark.skipif(not REPORT.is_file(), reason="final report absent")
def test_landing_table_matches_the_report() -> None:
    systems = json.loads(REPORT.read_text(encoding="utf-8"))["systems"]
    rows = re.findall(
        r'key: "(\w+)".*?id: "([\d.]+)", ood: "([\d.]+)"', LANDING.read_text(encoding="utf-8")
    )
    assert {key for key, _, _ in rows} == set(systems)
    for key, id_f1, ood_f1 in rows:
        assert id_f1 == f"{_f1(systems[key], 'id'):.4f}", key
        assert ood_f1 == f"{_f1(systems[key], 'ood'):.4f}", key


@pytest.mark.skipif(not REPORT.is_file(), reason="final report absent")
def test_landing_prose_numbers_match_the_report() -> None:
    systems = json.loads(REPORT.read_text(encoding="utf-8"))["systems"]
    text = LANDING.read_text(encoding="utf-8")
    assert f"strict F1 of {_f1(systems['regex'], 'ood'):.3f}" in text
    assert f"reached {_f1(systems['deberta'], 'ood'):.3f}" in text
    ood = systems["deberta"]["ood"]["metrics"]
    assert f"left {100 * ood['leaked_chars'] / ood['gold_chars']:.1f}% of PII" in text

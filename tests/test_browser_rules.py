"""The in-browser demo's rules and fusion are the Python ones (model v2.0)."""

from __future__ import annotations

import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from privymed.config import find_repo_root
from privymed.detectors.regex_v2 import RegexV2Detector
from privymed.hybrid.fusion import fuse
from privymed.io import read_documents
from privymed.schema import EntityType, Span

ROOT = find_repo_root()
TEXTS = [
    "Pt Ayesha Khan, 45M, CNIC 35202-1234567-1. Passport No: AB1234567; IBAN PK36 SCBL 0000 0011 "
    "2345 6702. Religion/Sect: Christian / Shia\nDOB 05/03/1990, March 2024 and 1 MARCH 11:45.",
    "PATIENT NAME: SARA ALI\nADDR: Flat 4F, Gulberg III, Lahore 54000, Pakistan\nMail a.b@site.org",
    "Vehicle involved: LEA-1234, van ABC 12 3456. serial: SN-99871X from Karachi, HTTPS://x.pk/a?b.",
    "\U0001f600 Dr. Imran Malik (042) 35761234, +92 300 1234567. ICD-10 E11.9 leads V4-V6. aged 7",
    "مریض عائشہ خان ۰۳۰۰ ۱۲۳۴۵۶۷ Works as school teacher at Beaconhouse\nEmployer: Pak Steel\n",
    "Occupation: driver",
    "Occupation: driver\n",
    "",
]


def _module(name: str):  # type: ignore[no-untyped-def]
    import importlib.util

    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_browser_rules_are_generated_from_the_python_rules() -> None:
    export = _module("export_browser_rules")
    assert export.OUT.read_text(encoding="utf-8") == export.render(), (
        "run: uv run python scripts/export_browser_rules.py"
    )


def _model_spans(rng: random.Random, text: str, gold: list[Span]) -> list[Span]:
    """Gold spans damaged the way a model damages them, plus a few random ones."""
    out: list[Span] = []
    bases = [(s.start, s.end, s.label) for s in gold]
    bases += [
        (a, a + rng.randint(1, 25), rng.choice(list(EntityType)))
        for a in (rng.randrange(len(text)) for _ in range(4 if text else 0))
    ]
    for start, end, label in sorted(bases, key=lambda b: b[:2]):
        kind = rng.random()
        if kind < 0.1:
            continue
        if kind < 0.4:
            start, end = start + rng.randint(-3, 3), end + rng.randint(-3, 3)
        if kind > 0.85:
            label = rng.choice(list(EntityType))
        start, end = max(start, out[-1].end if out else 0), min(end, len(text))
        if end > start:
            out.append(Span(start=start, end=end, label=label, score=0.5))
    return out


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_browser_rules_and_fusion_match_python(tmp_path: Path) -> None:
    rng = random.Random(7)
    docs: list[tuple[str, list[Span]]] = [(t, []) for t in TEXTS]
    dev = ROOT / "data/synthetic/v2/dev.jsonl"  # generated data, not in git
    if dev.is_file():
        docs += [(d.text, list(d.spans)) for d in read_documents(dev)]
    texts = [t for t, _ in docs]
    models = [_model_spans(rng, t, gold) for t, gold in docs]

    def u16(text: str, i: int) -> int:
        return len(text[:i].encode("utf-16-le")) // 2

    cases = [
        {"text": t, "model": [{"start": u16(t, s.start), "end": u16(t, s.end),
                               "label": s.label.value, "score": s.score} for s in m]}
        for t, m in zip(texts, models, strict=True)
    ]  # fmt: skip
    (tmp_path / "in.json").write_text(json.dumps(cases), encoding="utf-8")
    subprocess.run(
        ["node", "web/scripts/fuse_parity.ts", str(tmp_path / "in.json"),
         str(tmp_path / "out.json")],
        cwd=ROOT, check=True, capture_output=True,
    )  # fmt: skip
    got = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    detector = RegexV2Detector()

    def js(spans: list[dict[str, object]]) -> list[tuple[object, ...]]:
        return [(s["start"], s["end"], s["label"]) for s in spans]

    def py(text: str, spans: list[Span]) -> list[tuple[object, ...]]:
        return [(u16(text, s.start), u16(text, s.end), s.label.value) for s in spans]

    bad = []
    for i, (t, m, g) in enumerate(zip(texts, models, got, strict=True)):
        regex = detector.detect(t)
        if js(g["regex"]) != py(t, regex) or js(g["fused"]) != py(t, fuse(t, m, regex, v2=True)):
            bad.append(i)
    assert not bad, f"{len(bad)} of {len(texts)} texts differ, first: {bad[:5]}"

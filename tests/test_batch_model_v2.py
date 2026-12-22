"""privymed-batch runs detection model v2.0 (19 types), like the server.

Until 2026-12-22 the batch tool still built the v1.2 hybrid (9 types), so a bulk job left
passport numbers, IBANs, places and castes visible that the web app redacts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from privymed import batch
from privymed.batch_columns import header_label
from privymed.release import MODEL_VERSION, MODEL_VERSION_V1
from privymed.schema import EntityType, Span

NOTE = (
    "Age: 47, Religion: Shia. Passport No: AB1234567, IBAN PK00 TEST 0000 0012 3456 7890. "
    "Call 0300-5550123."
)


def run(tmp_path: Path, text: str, *extra: str) -> tuple[str, dict[str, Any]]:
    src, out = tmp_path / "in.jsonl", tmp_path / "out.jsonl"
    src.write_text(json.dumps({"text": text}) + "\n", encoding="utf-8")
    args = batch.parser().parse_args(
        ["--input", str(src), "--output", str(out), "--overwrite", *extra]
    )
    report = batch.run_job(args)
    return json.loads(out.read_text("utf-8"))["text"], report


def test_v2_rules_hide_the_new_types_and_keep_ages_visible(tmp_path: Path) -> None:
    out, report = run(tmp_path, NOTE, "--system", "regex_v2")
    for value in ("AB1234567", "PK00 TEST", "Shia", "0300-5550123"):
        assert value not in out
    assert "47" in out  # owner decision 2026-12-17: ages stay visible
    assert report["model_version"] == MODEL_VERSION
    assert report["types_left_visible"] == ["AGE", "EMPLOYER", "OCCUPATION"]


def test_also_redact_hides_ages(tmp_path: Path) -> None:
    out, report = run(tmp_path, NOTE, "--system", "regex_v2", "--also-redact", "age")
    assert "47" not in out and "[AGE]" in out
    assert report["types_left_visible"] == ["EMPLOYER", "OCCUPATION"]


def test_also_redact_only_takes_types_that_are_off(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="also-redact"):
        run(tmp_path, NOTE, "--system", "regex_v2", "--also-redact", "PATIENT")


def test_default_system_is_the_servers_model() -> None:
    from privymed.api.app import SYSTEMS, _onnx_dir

    assert batch.parser().parse_args(["--input", "a", "--output", "b"]).system == "hybrid"
    for name in ("hybrid", "hybrid_v1"):
        assert batch.model_dir(name) == _onnx_dir(SYSTEMS[name]["model"])
        assert batch.SYSTEMS[name][1] == SYSTEMS[name]["model_version"]
    assert batch.SYSTEMS["hybrid_v1"][1] == MODEL_VERSION_V1


@pytest.mark.parametrize(("system", "v2"), [("hybrid", True), ("hybrid_v1", False)])
def test_hybrid_uses_its_own_rules(system: str, v2: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    from privymed.onnx import runtime

    used: list[Path] = []

    class NoModel:
        def __init__(self, path: Path, *_: Any, **__: Any) -> None:
            used.append(path)

        def detect_batch(self, texts: list[str]) -> list[list[Span]]:
            return [[] for _ in texts]

    monkeypatch.setattr(runtime, "OnnxDetector", NoModel)
    cfg = batch.WorkerConfig(system, "label", False, None, None, 8)
    labels = {s.label for s in batch.build_detector(cfg).detect_batch([NOTE])[0]}
    assert used == [batch.model_dir(system)]
    assert ({EntityType.GOV_ID, EntityType.FINANCIAL} <= labels) is v2


def test_missing_model_stops_before_any_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(batch, "model_dir", lambda _system: Path("models/onnx/not-there"))
    with pytest.raises(SystemExit, match="no model for --system hybrid"):
        run(tmp_path, NOTE)
    assert not (tmp_path / "out.jsonl").exists()


def test_resume_refuses_different_visible_types(tmp_path: Path) -> None:
    src = tmp_path / "in.jsonl"
    src.write_text("".join(json.dumps({"text": NOTE}) + "\n" for _ in range(4)), "utf-8")
    argv = ["--input", str(src), "--output", str(tmp_path / "o.jsonl"), "--system", "regex_v2"]
    argv += ["--chunk", "2"]
    batch.run_job(batch.parser().parse_args([*argv, "--max-chunks", "1"]))
    with pytest.raises(SystemExit, match="settings"):
        batch.run_job(batch.parser().parse_args([*argv, "--resume", "--also-redact", "AGE"]))


def test_v2_header_words() -> None:
    expected = {
        "passport_no": EntityType.GOV_ID,
        "NICOP": EntityType.GOV_ID,
        "iban": EntityType.FINANCIAL,
        "Caste": EntityType.GROUP,
        "religion": EntityType.GROUP,
        "district": EntityType.LOCATION,
        "patient_phone": EntityType.PHONE,  # whose phone it is does not make it a name
        "father_cnic": EntityType.CNIC,
        "patient_id": EntityType.ID,
        "doctor_name": EntityType.STAFF,
    }
    assert {name: header_label(name) for name in expected} == expected

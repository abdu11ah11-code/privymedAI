"""Sign-off helpers: when a labelled copy is needed, the Markdown certificate, input checks."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from privymed import batch, signoff
from privymed.signoff import Review, needs_copy, to_markdown


def job(tmp_path: Path, rows: int = 4) -> Path:
    src, out = tmp_path / "in.csv", tmp_path / "out.csv"
    lines = [f"{i},Pt Ayesha Khan seen on 05/03/2024" for i in range(rows)]
    src.write_text("mrn,note\n" + "\n".join(lines) + "\n", "utf-8")
    argv = ["--input", str(src), "--output", str(out), "--system", "regex_v2"]
    batch.run_job(batch.parser().parse_args(argv))
    return out


@pytest.mark.parametrize(
    ("report", "expected"),
    [
        ({"mode": "label"}, False),
        ({"mode": "surrogate"}, True),
        ({"mode": "pseudonym", "dates_shifted": True}, True),
        ({"mode": "label", "dates": {"shift": "per patient"}}, True),  # older reports: no flag
        ({"mode": "label", "dates": {}, "dates_shifted": False}, False),  # the flag wins
    ],
)
def test_needs_copy(report: dict[str, Any], expected: bool) -> None:
    assert needs_copy(report) is expected


def certificate(**changes: Any) -> dict[str, Any]:
    cert: dict[str, Any] = {
        "certificate": "0123abcd",
        "decision": "APPROVED",
        "signed": "2026-12-24T10:00:00+00:00",
        "reviewer": "A. Reviewer",
        "statement": signoff.STATEMENT,
        "output": {"kind": "csv", "sha256": "f" * 64, "records": 12_000},
        "check": {
            "labelled_copy_sha256": None,
            "records_checked": 100,
            "records_with_something_visible": 0,
            "accepted_at_most": 0,
            "types_visible": {},
            "share_of_records_95_upper_limit": 0.0295,
        },
        "privymed_release": "test",
        "job": {"system": "regex_v2", "model_version": "2.0", "mode": "label"},
        "limits": signoff.LIMITS,
    }
    cert.update(changes)
    return cert


def test_markdown_certificate_states_the_check_and_its_limits() -> None:
    page = to_markdown(certificate())
    assert page.startswith("# Release certificate 0123abcd\n")
    assert "| Decision | **APPROVED** |" in page
    assert "| Records in the output | 12,000 |" in page
    assert "| Checked on | the output itself |" in page
    assert "| What was visible (records) | nothing |" in page
    assert "up to 2.9% (95% upper limit)" in page
    assert "| Types left visible on purpose | none |" in page
    assert "| Replaced | nothing |" in page
    assert all(f"- {line}" in page for line in signoff.LIMITS)


def test_markdown_certificate_escapes_the_reviewer_and_lists_findings() -> None:
    cert = certificate(reviewer="A | B")
    cert["check"].update(labelled_copy_sha256="a" * 64, types_visible={"DATE": 2, "PATIENT": 1})
    cert["job"].update(types_left_visible=["AGE"], replacements_by_label={"PATIENT": 1234})
    page = to_markdown(cert)
    assert "| Reviewer | A \\| B |" in page
    assert f"a labelled copy, SHA-256 `{'a' * 64}`" in page
    assert "| What was visible (records) | DATE in 2, PATIENT in 1 |" in page
    assert "| Types left visible on purpose | AGE |" in page
    assert "| Replaced | PATIENT 1,234 |" in page


def test_review_needs_a_name_a_sample_and_a_limit(tmp_path: Path) -> None:
    out = job(tmp_path)
    with pytest.raises(SystemExit, match="--reviewer"):
        Review(out, "  A  ")
    with pytest.raises(SystemExit, match="--sample must be at least 1"):
        Review(out, "A. Reviewer", sample=0)
    with pytest.raises(SystemExit, match="--accept at least 0"):
        Review(out, "A. Reviewer", accept=-1)
    assert Review(out, "  A.   Reviewer ").state["reviewer"] == "A. Reviewer"  # spaces collapsed


def test_verify_command_reports_a_match_and_refuses_a_change(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = job(tmp_path)
    review = Review(out, "A. Reviewer", sample=2)
    for index in review.state["sample"]:
        review.answer(index, [])
    review.sign()
    argv = ["verify", "--output", str(out), "--certificate", str(review.certificate)]
    signoff.main(argv)
    assert (
        "This is the output that was signed for. Decision then: APPROVED."
        in capsys.readouterr().out
    )
    out.write_text(out.read_text("utf-8") + "\n", "utf-8")
    with pytest.raises(SystemExit, match="NOT the output that was signed for"):
        signoff.main(argv)
    with pytest.raises(SystemExit, match="--output does not exist"):
        signoff.main(["verify", "--output", str(tmp_path / "gone.csv"), "--certificate", "x"])

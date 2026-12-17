"""privymed-batch (PKLI Phase 1): streaming, order, resume, CSV/JSONL encodings.

Uses the regex system (no model) on hand-written synthetic text."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import pytest

from privymed import batch

NOTES = [
    "Pt Amina Khan seen on 03/02/2025, call 0300-5550123.",
    "",
    "MRN 88-41207 reviewed. No change.",
    "Email zara.q@example.com about the CNIC 35202-1234567-1.",
    "Plain note without identifiers.",
    "Follow up on 12/12/2024 at 0321-5550999.",
    "Ünïcode note with emoji 😀 and phone 0300-5550123.",
]


def run(tmp_path: Path, src: Path, *extra: str) -> dict[str, object]:
    out = tmp_path / ("out" + src.suffix)
    args = batch.parser().parse_args(
        ["--input", str(src), "--output", str(out), "--system", "regex", "--chunk", "2", *extra]
    )
    return batch.run_job(args)


def jsonl(tmp_path: Path, name: str = "in.jsonl", newline: str = "\n") -> Path:
    path = tmp_path / name
    lines = [
        json.dumps({"id": i, "text": t, "keep": "x"}, ensure_ascii=False)
        for i, t in enumerate(NOTES)
    ]
    path.write_bytes(newline.join(lines).encode("utf-8") + newline.encode())
    return path


def test_jsonl_keeps_order_and_other_fields(tmp_path: Path) -> None:
    report = run(tmp_path, jsonl(tmp_path))
    rows = [json.loads(x) for x in (tmp_path / "out.jsonl").read_text("utf-8").splitlines()]
    assert [r["id"] for r in rows] == list(range(len(NOTES)))
    assert all(r["keep"] == "x" for r in rows)
    assert "0300-5550123" not in (tmp_path / "out.jsonl").read_text("utf-8")
    assert rows[1]["text"] == "" and rows[4]["text"] == NOTES[4]
    assert report["records"] == len(NOTES)
    saved = json.loads((tmp_path / "out.jsonl.report.json").read_text("utf-8"))
    assert saved["replacements_by_label"]  # counts only
    assert not any(t and t in json.dumps(saved) for t in NOTES)


def test_resume_after_a_stop_gives_the_same_output(tmp_path: Path) -> None:
    src = jsonl(tmp_path)
    full = tmp_path / "full"
    full.mkdir()
    run(full, src)
    stopped = run(tmp_path, src, "--max-chunks", "2")
    assert stopped == {"stopped_early": True, "records_done": 4}
    # a half-written chunk after the checkpoint must be dropped on resume
    with (tmp_path / "out.jsonl").open("ab") as fh:
        fh.write(b'{"id": 99, "text": "partial')
    run(tmp_path, src, "--resume")
    assert (tmp_path / "out.jsonl").read_bytes() == (full / "out.jsonl").read_bytes()
    assert not (tmp_path / "out.jsonl.checkpoint.json").exists()


def test_resume_refuses_a_changed_input(tmp_path: Path) -> None:
    src = jsonl(tmp_path)
    run(tmp_path, src, "--max-chunks", "1")
    src.write_text(src.read_text("utf-8") + '{"id": 7, "text": "more"}\n', encoding="utf-8")
    with pytest.raises(SystemExit, match="input changed"):
        run(tmp_path, src, "--resume")


def test_existing_output_is_not_overwritten_silently(tmp_path: Path) -> None:
    src = jsonl(tmp_path)
    run(tmp_path, src)
    with pytest.raises(SystemExit, match="exists"):
        run(tmp_path, src)


def test_crlf_bom_csv_with_multiline_cells(tmp_path: Path) -> None:
    src = tmp_path / "in.csv"
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(["id", "note", "code"])
    for i, t in enumerate(NOTES):
        writer.writerow([i, t.replace(". ", ".\r\n"), f"C{i}"])
    src.write_bytes(b"\xef\xbb\xbf" + buf.getvalue().encode("utf-8"))
    run(tmp_path, src, "--columns", "note")
    raw = (tmp_path / "out.csv").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbfid,note,code\r\n")
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")))
    assert [r[0] for r in rows[1:]] == [str(i) for i in range(len(NOTES))]
    assert [r[2] for r in rows[1:]] == [f"C{i}" for i in range(len(NOTES))]
    assert "\r\n" in rows[3][1]  # line break inside a cell survives
    assert "Ünïcode" in rows[7][1] and "😀" in rows[7][1]
    assert "0300-5550123" not in raw.decode("utf-8")


def test_csv_needs_known_columns(tmp_path: Path) -> None:
    src = tmp_path / "in.csv"
    src.write_text("id,note\r\n1,hello\r\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="not in the CSV header"):
        run(tmp_path, src, "--columns", "missing")


def test_two_workers_keep_order(tmp_path: Path) -> None:
    src = jsonl(tmp_path)
    one = tmp_path / "one"
    one.mkdir()
    run(one, src)
    run(tmp_path, src, "--workers", "2", "--chunk", "4")
    assert (tmp_path / "out.jsonl").read_bytes() == (one / "out.jsonl").read_bytes()


# ------------------------------------------------------------------ review fixes (Phase 1)
def test_resume_refuses_changed_settings(tmp_path: Path) -> None:
    src = jsonl(tmp_path)
    run(tmp_path, src, "--max-chunks", "1")
    with pytest.raises(SystemExit, match="settings"):
        run(tmp_path, src, "--resume", "--mode", "mask")


def test_resume_refuses_a_different_pseudonym_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = jsonl(tmp_path)
    monkeypatch.setenv("PRIVYMED_PSEUDONYM_KEY", "synthetic-key-AAAAAAAAAAAA")
    run(tmp_path, src, "--mode", "pseudonym", "--max-chunks", "1")
    ckpt = (tmp_path / "out.jsonl.checkpoint.json").read_text("utf-8")
    assert "synthetic-key" not in ckpt
    monkeypatch.setenv("PRIVYMED_PSEUDONYM_KEY", "synthetic-key-BBBBBBBBBBBB")
    with pytest.raises(SystemExit, match="settings"):
        run(tmp_path, src, "--mode", "pseudonym", "--resume")


def test_jsonl_rejects_non_text_fields_and_non_objects(tmp_path: Path) -> None:
    src = tmp_path / "bad.jsonl"
    src.write_text('{"text": {"name": "Amina Khan"}}\n', encoding="utf-8")
    with pytest.raises(SystemExit, match="not text"):
        run(tmp_path, src)
    src.write_text('["Amina Khan"]\n', encoding="utf-8")
    with pytest.raises(SystemExit, match="not an object"):
        run(tmp_path, src, "--overwrite")


def test_ragged_csv_cells_are_checked(tmp_path: Path) -> None:
    src = tmp_path / "in.csv"
    src.write_bytes(b"id,code\r\n1,C1,Pt Amina Khan call 0300-5550123\r\n2,C2\r\n")
    run(tmp_path, src, "--columns", "code")
    out = (tmp_path / "out.csv").read_text("utf-8")
    assert "0300-5550123" not in out and "[PHONE]" in out


def test_no_text_columns_with_workers(tmp_path: Path) -> None:
    src = tmp_path / "in.csv"
    src.write_bytes(b"patient_name,hb\r\nAmina Khan,11\r\nBilal Ahmed,12\r\n")
    report = run(tmp_path, src, "--workers", "2")
    assert (tmp_path / "out.csv").read_text("utf-8").splitlines()[1] == "[PATIENT],11"
    assert report["text_cells_checked"] == 0


def test_duplicate_headers_are_refused(tmp_path: Path) -> None:
    src = tmp_path / "in.csv"
    src.write_bytes(b"name,name\r\nA,B\r\n")
    with pytest.raises(SystemExit, match="duplicate"):
        run(tmp_path, src)


def test_surrogate_with_seed_is_repeatable_across_workers_and_resume(tmp_path: Path) -> None:
    src = jsonl(tmp_path)
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    run(a, src, "--mode", "surrogate", "--seed", "7")
    run(b, src, "--mode", "surrogate", "--seed", "7", "--workers", "2", "--max-chunks", "1")
    run(b, src, "--mode", "surrogate", "--seed", "7", "--workers", "2", "--resume")
    assert (a / "out.jsonl").read_bytes() == (b / "out.jsonl").read_bytes()

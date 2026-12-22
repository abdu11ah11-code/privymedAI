"""Word and PDF input (launch plan 3.5): all the text, none of the hidden parts."""

from __future__ import annotations

import contextlib
import csv
import io
import json
import logging
import zipfile
from pathlib import Path
from typing import Any

import pytest

from privymed import docs_cli, documents
from privymed.documents import DocumentError, extract, write_docx
from privymed.redaction.pseudonym import KEY_ENV

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
SECRET = "Zarina Qadeer"
URDU = "\u0644\u0627\u06c1\u0648\u0631"


def p(text: str) -> str:
    return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"


def docx(body: str, **parts: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("word/document.xml", f'<w:document xmlns:w="{W}"><w:body>{body}</w:body>'
                   "</w:document>")  # fmt: skip
        for name, content in parts.items():
            z.writestr(f"word/{name}.xml", f'<w:x xmlns:w="{W}">{content}</w:x>')
        z.writestr("docProps/core.xml", f"<creator>{SECRET}</creator>")
        z.writestr("word/media/image1.png", b"not a real image")
    return out.getvalue()


def pdf(*pages: list[str]) -> bytes:
    """A small PDF with one text line per string."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", "", "<< /Type /Font /Subtype /Type1 "
               "/BaseFont /Helvetica >>"]  # fmt: skip
    kids = []
    for lines in pages:
        shown = " ".join(f"({line}) Tj T*" for line in lines)
        stream = f"BT /F1 11 Tf 14 TL 50 780 Td {shown} ET"
        kids.append(f"{len(objects) + 1} 0 R")
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents "
            f"{len(objects) + 2} 0 R /Resources << /Font << /F1 3 0 R >> >> >>"
        )
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out, offsets = "%PDF-1.4\n", []
    for n, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{obj}\nendobj\n"
    start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n"
    return out.encode("latin-1")


# ------------------------------------------------------------------ Word
def test_word_text_from_every_part() -> None:
    row = f"<w:tbl><w:tr><w:tc>{p('CNIC')}</w:tc><w:tc>{p('one')}{p('two')}</w:tc></w:tr></w:tbl>"
    split = "<w:p><w:r><w:t>Aye</w:t></w:r><w:r><w:t>sha</w:t><w:tab/><w:t>Khan</w:t></w:r></w:p>"
    data = docx(
        split + row + p(URDU),
        header1=p("in header"),
        footer2=p("in footer"),
        footnotes=p("in footnote"),
        comments=p("in comment"),
    )
    doc = extract(data, "docx")
    lines = [line.strip() for line in doc.text.split("\n") if line.strip()]
    assert lines == [
        "in header", "Ayesha\tKhan", "CNIC\tone two", URDU, "in footer", "in footnote",
        "in comment",
    ]  # fmt: skip
    assert doc.images == 1


def test_word_hidden_content_stays_out() -> None:
    body = (
        p("kept")
        + f"<w:p><w:del><w:r><w:delText>{SECRET}</w:delText></w:r></w:del>"
        + f'<w:r><w:instrText>HYPERLINK "mailto:{SECRET}"</w:instrText></w:r></w:p>'
    )
    text = extract(docx(body), "docx").text
    assert text == "kept"


def test_text_box_is_read_once() -> None:
    mc = "http://schemas.openxmlformats.org/markup-compatibility/2006"
    box = f"<w:txbxContent>{p('boxed')}</w:txbxContent>"
    body = (
        f'<w:p><w:r><mc:AlternateContent xmlns:mc="{mc}"><mc:Choice>{box}</mc:Choice>'
        f"<mc:Fallback>{box}</mc:Fallback></mc:AlternateContent></w:r></w:p>"
    )
    assert extract(docx(body), "docx").text == "boxed"


def test_hostile_word_files_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("word/document.xml", '<!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>')
    deep = docx("<w:sdt>" * 20_000 + p("deep") + "</w:sdt>" * 20_000)
    for data in (out.getvalue(), b"PK not a zip", b"", docx("<w:p>")):
        with pytest.raises(DocumentError) as err:
            extract(data, "docx")
        assert "aaaa" not in str(err.value)
    with contextlib.suppress(DocumentError):  # very deep nesting: read or refused, no crash
        assert extract(deep, "docx").text == "deep"
    monkeypatch.setattr(documents, "MAX_PART_BYTES", 100)
    with pytest.raises(DocumentError, match="unpacks"):
        extract(docx(p("x" * 200)), "docx")


def test_new_word_file_round_trip_and_no_properties() -> None:
    text = "Pt [PATIENT] <b> & co\n\nHb\t12.3\n" + URDU
    data = write_docx(text)
    assert extract(data, "docx").text == text
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert sorted(z.namelist()) == ["[Content_Types].xml", "_rels/.rels", "word/document.xml"]


# ------------------------------------------------------------------ PDF
def test_pdf_text_and_scanned_pages() -> None:
    pytest.importorskip("pypdfium2")
    doc = extract(pdf(["Name: Ayesha Khan", "Hb 12.3"], []), "pdf")
    assert doc.text == "Name: Ayesha Khan\nHb 12.3"
    assert (doc.pages, doc.pages_without_text) == (2, 1)


def test_pdf_lines_broken_by_the_margin_are_joined() -> None:
    pytest.importorskip("pypdfium2")
    long = "The patient was reviewed in the clinic this morning by Ayesha"
    doc = extract(pdf([long, "Khan and sent home on the same treatment as before", "Phone: 1"]),
                  "pdf")  # fmt: skip
    assert "Ayesha Khan and sent" in doc.text and "\nPhone: 1" in doc.text


def test_bad_pdf_and_other_types() -> None:
    pytest.importorskip("pypdfium2")
    for data, kind in ((b"%PDF-1.4 broken", "pdf"), (b"x", "doc"), (b"\xff\xfe\x00", "txt")):
        with pytest.raises(DocumentError):
            extract(data, kind)


# ------------------------------------------------------------------ the folder tool
@pytest.fixture
def folder(tmp_path: Path) -> Path:
    src = tmp_path / "in"
    (src / "ward").mkdir(parents=True)
    note = f"Pt {SECRET} seen on 05/03/2024. Phone 0300-5550123."
    (src / f"{SECRET}.docx").write_bytes(docx(p(note)))
    (src / "ward" / "b.txt").write_text(note.replace("05/03", "15/03"), "utf-8")
    (src / "broken.docx").write_bytes(b"nope")
    (src / "photo.png").write_bytes(b"x")
    return src


def convert(src: Path, *extra: str) -> tuple[dict[str, str], dict[str, Any]]:
    dst = src.parent / "out"
    argv = ["--input", str(src), "--output", str(dst), "--system", "regex_v2", *extra]
    docs_cli.main(argv)
    texts = {f.stem: f.read_text("utf-8") for f in dst.glob("*.txt")}
    return texts, json.loads((dst / "report.json").read_text("utf-8"))


def test_folder_is_redacted_without_names_anywhere(
    folder: Path, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    index = folder.parent / "private" / "index.csv"
    with caplog.at_level(logging.DEBUG):
        texts, report = convert(folder, "--index", str(index))
    assert len(texts) == 2
    assert all("[PATIENT]" in t and "0300" not in t for t in texts.values())
    assert report["by_status"] == {"redacted": 2, "not read": 1}
    assert report["files_of_other_types_skipped"] == 1 and report["images_not_read"] == 1
    said = capsys.readouterr()
    everything = json.dumps(report) + caplog.text + said.out + said.err + "".join(texts.values())
    assert SECRET not in everything and "photo" not in everything
    with index.open(encoding="utf-8", newline="") as fh:
        rows = {r["file"]: r["document"] for r in csv.DictReader(fh)}
    assert set(rows) == {f"{SECRET}.docx", "ward/b.txt", "broken.docx"}


def test_patient_list_keeps_intervals(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(KEY_ENV, "test key, not a secret")
    patients = folder.parent / "patients.csv"
    patients.write_text(f"file,patient\n{SECRET}.docx,7\nward/b.txt,7\n", "utf-8")
    texts, _ = convert(folder, "--mode", "surrogate", "--patients", str(patients))
    a, b = texts.values()
    assert a.split(" seen")[0] == b.split(" seen")[0] and SECRET not in a

    from datetime import datetime

    days = [datetime.strptime(t.split(" on ")[1][:10], "%d/%m/%Y") for t in (a, b)]
    assert abs((days[0] - days[1]).days) == 10


def test_word_output(folder: Path) -> None:
    convert(folder, "--to", "docx")
    made = sorted((folder.parent / "out").glob("*.docx"))
    assert len(made) == 2
    assert all("[PATIENT]" in extract(f.read_bytes(), "docx").text for f in made)


def test_unsafe_places_are_refused(folder: Path) -> None:
    out = folder.parent / "out"
    base = ["--system", "regex_v2", "--input", str(folder)]
    for extra in (
        ["--output", str(folder / "out")],
        ["--output", str(out), "--index", str(out / "index.csv")],
        ["--output", str(folder.parent)],
        ["--output", str(out), "--shift-dates"],
    ):
        with pytest.raises(SystemExit):
            docs_cli.main([*base, *extra])
    assert not out.exists()


# ------------------------------------------------------------------ the web app
def test_upload_needs_sign_in_and_returns_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from fastapi.testclient import TestClient

    from privymed.api import app as api
    from privymed.api import auth_routes
    from privymed.api.accounts import AccountStore

    monkeypatch.setenv("PRIVYMED_WARMUP", "0")
    store = AccountStore(tmp_path / "a.db")
    institute = store.create_institute("Test Clinic")
    store.create_user(institute, "bilal", "correct horse battery", "researcher")
    store.create_user(institute, "vera", "correct horse battery", "viewer")
    auth_routes.set_store(store)
    auth_routes.limiter.failures.clear()
    data = docx(p(f"Pt {SECRET}"))
    word = {"x-file-kind": "docx"}
    try:
        with TestClient(api.app, raise_server_exceptions=False) as c, caplog.at_level("DEBUG"):
            assert c.post("/api/extract", content=data, headers=word).status_code == 401
            for name, status in (("vera", 403), ("bilal", 200)):
                login = {"username": name, "password": "correct horse battery"}
                csrf = c.post("/api/auth/login", json=login).json()["csrf"]
                assert c.post("/api/extract", content=data, headers=word).status_code == 403
                h = {**word, "x-csrf-token": csrf}
                r = c.post("/api/extract", content=data, headers=h)
                assert r.status_code == status
            assert r.json() == {
                "text": f"Pt {SECRET}", "pages": 0, "pages_without_text": 0, "images": 1,
            }  # fmt: skip
            assert c.post("/api/extract", content=b"x", headers=h).status_code == 422
            assert (
                c.post("/api/extract", content=docx(p("a" * 10_001)), headers=h).status_code == 413
            )
            big = b"x" * (api.UPLOAD_BODY_BYTES + 1)
            assert c.post("/api/extract", content=big, headers=h).status_code == 413
            assert (
                c.post(
                    "/api/extract", content=b"x", headers={**h, "x-file-kind": "exe"}
                ).status_code
                == 422
            )
    finally:
        auth_routes.set_store(None)
    assert SECRET not in caplog.text
    raw = b"".join(f.read_bytes() for f in tmp_path.glob("a.db*"))
    assert SECRET.encode() not in raw
    store.close()

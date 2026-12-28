"""Plain-text extraction and file-kind detection (no Word or PDF needed)."""

from __future__ import annotations

import pytest

from privymed.documents import MAX_FILE_BYTES, DocumentError, extract, kind_of


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("note.txt", "txt"),
        ("Letter.DOCX", "docx"),
        ("scan.final.pdf", "pdf"),
        ("old.doc", None),
        ("README", None),
        ("archive.pdf.zip", None),
    ],
)
def test_kind_of_reads_the_last_suffix_case_insensitively(name: str, kind: str | None) -> None:
    assert kind_of(name) == kind


def test_text_line_ends_are_unified_and_blank_runs_shortened() -> None:
    data = "\ufeffline one\r\nline two\rline three\f\n\n\n\nlast\vend\n\n".encode()
    doc = extract(data, "txt")
    assert doc.kind == "txt"
    assert doc.text == "line one\nline two\nline three\n\nlast\nend"
    assert (doc.pages, doc.pages_without_text, doc.images) == (0, 0, 0)


def test_text_control_characters_are_dropped_but_tabs_kept() -> None:
    doc = extract(b"a\tb\x00c\x07d\x1be", "txt")
    assert doc.text == "a\tbcde"


def test_files_over_the_size_limit_are_refused_before_reading() -> None:
    with pytest.raises(DocumentError, match="larger than"):
        extract(b"x" * (MAX_FILE_BYTES + 1), "txt")

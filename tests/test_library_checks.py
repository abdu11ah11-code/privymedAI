"""Unit tests for the dataset library's file name, file content and text checks."""

from __future__ import annotations

import pytest

from privymed.api.accounts import AccountError
from privymed.api.library import MAX_FILE_BYTES, MAX_NAME, check_content, check_name, clean_text


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("notes.txt", ("notes.txt", "txt")),
        ("  Ward (2) notes.TXT ", ("Ward (2) notes.TXT", "txt")),
        ("export_v1.2.jsonl", ("export_v1.2.jsonl", "jsonl")),
        ("table-1.CSV", ("table-1.CSV", "csv")),
    ],
)
def test_check_name_keeps_the_display_name_and_reads_the_kind(
    name: str, expected: tuple[str, str]
) -> None:
    assert check_name(name) == expected


@pytest.mark.parametrize(
    ("name", "detail"),
    [
        ("", "file name"),
        ("a..b.txt", "file name"),
        (".hidden.txt", "file name"),
        ("notes/2024.txt", "file name"),
        ("x" * MAX_NAME + ".txt", "file name"),
        ("README", "only .txt"),
        ("notes.txt.exe", "only .txt"),
    ],
)
def test_check_name_refuses_unsafe_or_unknown_names(name: str, detail: str) -> None:
    with pytest.raises(AccountError, match=detail):
        check_name(name)


def test_check_content_accepts_each_format() -> None:
    check_content(b"plain text\n", "txt")
    check_content(b'{"a": [1, 2]}', "json")
    check_content(b'{"a": 1}\n\n{"b": "x\xe2\x80\xa8y"}\n', "jsonl")  # U+2028 inside a string
    check_content(b"id,text\n1,hello\n", "csv")


@pytest.mark.parametrize(
    ("data", "kind", "detail"),
    [
        (b"x" * (MAX_FILE_BYTES + 1), "txt", "at most 2 MB"),
        (b"[" * 100_000 + b"]" * 100_000, "json", "not valid JSON"),
        (b'{"a": 1}\n[', "jsonl", "not valid JSONL"),
    ],
)
def test_check_content_refuses_oversized_or_broken_files(
    data: bytes, kind: str, detail: str
) -> None:
    with pytest.raises(AccountError, match=detail):
        check_content(data, kind)


def test_check_content_messages_never_echo_the_file() -> None:
    with pytest.raises(AccountError) as err:
        check_content(b'{"name": "Zarina Qadeer"', "json")
    assert "Zarina" not in str(err.value)


def test_clean_text_collapses_whitespace_and_checks_length() -> None:
    assert clean_text("  Synthetic \n cardiology\tnotes ", "title", 3, 120) == (
        "Synthetic cardiology notes"
    )
    with pytest.raises(AccountError, match="title must be 3-120 characters"):
        clean_text("  a  ", "title", 3, 120)
    with pytest.raises(AccountError, match="reason must be 10-500 characters"):
        clean_text("r" * 501, "reason", 10, 500)

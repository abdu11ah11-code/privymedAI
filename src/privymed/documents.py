"""Read the text of Word (.docx), PDF and plain-text files (launch plan 3.5).

Only text is taken out, and outputs are always new files built from redacted text
(``write_docx``), never edited copies. So nothing that hides in an office file can pass
through: author and title properties, tracked deletions, embedded images and files, link
targets, form data, thumbnails.

* **Word:** body, tables, text boxes, headers, footers, footnotes, endnotes and comments.
  Cells of a row are joined by a tab. Tracked deletions, field codes and images are left out.
* **PDF:** the text layer (needs the optional ``pypdfium2``, group ``documents``). A page
  without text, such as a scan, is reported and not read: OCR is NOT IMPLEMENTED. Lines
  broken by the page width are joined again, because a name split between two lines is easier
  to miss; columns and tables come out in the file's own order.
* **Limits** guard against broken or hostile files: file size, unpacked size, pages.

Errors carry a fixed reason only, never a file name or content.
"""

from __future__ import annotations

import io
import re
import threading
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import pairwise
from xml.etree import ElementTree
from xml.sax.saxutils import escape

MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_PART_BYTES = 50 * 1024 * 1024  # one unpacked XML part (a small zip can unpack to gigabytes)
MAX_PAGES = 500
KINDS = ("docx", "pdf", "txt")
_PARTS = re.compile(r"word/(document|header\d*|footer\d*|footnotes|endnotes|comments)\.xml")
# Headers first and notes last, as a reader sees them.
_ORDER = ("header", "document", "footer", "footnotes", "endnotes", "comments")
_BLANKS = re.compile(r"\n{3,}")
_LABEL = re.compile(r"\s*[^\s:][^:]{0,30}:")  # "Name:", "Date of birth:"
_pdfium = threading.Lock()  # PDFium is not thread-safe


class DocumentError(ValueError):
    """The file cannot be read; the message is a fixed reason that is safe to show."""


@dataclass(frozen=True)
class Extracted:
    """Text taken out of one file, with counts of what could not be read."""

    text: str
    kind: str
    pages: int = 0  # PDF only
    pages_without_text: int = 0  # PDF only: scans or images, not read
    images: int = 0  # pictures in the file, not read


def kind_of(name: str) -> str | None:
    """The supported kind for a file name, from its last suffix (any case), or None."""
    suffix = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return suffix if suffix in KINDS else None


def extract(data: bytes, kind: str) -> Extracted:
    """Read the text of a ``docx``, ``pdf`` or ``txt`` file.

    Raises ``DocumentError`` with a fixed reason for files that are too large,
    unreadable, not UTF-8 (text) or of another kind.
    """
    if len(data) > MAX_FILE_BYTES:
        raise DocumentError(f"the file is larger than {MAX_FILE_BYTES // 1024**2} MB")
    if kind == "docx":
        return _docx(data)
    if kind == "pdf":
        return _pdf(data)
    if kind == "txt":
        try:
            return Extracted(_clean(data.decode("utf-8-sig")), "txt")
        except UnicodeDecodeError:
            raise DocumentError("the text file is not UTF-8") from None
    raise DocumentError("only .docx, .pdf and .txt files are supported")


def _clean(text: str) -> str:
    """One kind of line end, no control characters, at most one blank line in a row."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n").replace("\v", "\n")
    text = "".join(c for c in text if c in "\n\t" or (c >= " " and not "\ud800" <= c <= "\udfff"))
    return _BLANKS.sub("\n\n", text).strip("\n")


# ------------------------------------------------------------------ Word
def _docx(data: bytes) -> Extracted:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = [i for i in z.infolist() if _PARTS.fullmatch(i.filename)]
            if not any(i.filename == "word/document.xml" for i in infos):
                raise DocumentError("this is not a Word (.docx) file")
            infos.sort(key=lambda i: (_rank(i.filename), i.filename))
            images = sum(n.startswith("word/media/") for n in z.namelist())
            texts = [_part_text(_read_part(z, i)) for i in infos]
    except (
        zipfile.BadZipFile,
        ElementTree.ParseError,
        RuntimeError,
        NotImplementedError,
        EOFError,
    ):
        # RuntimeError: a password; NotImplementedError: unknown compression
        raise DocumentError("the Word file is damaged, protected or in an old format") from None
    return Extracted(_clean("\n\n".join(t for t in texts if t.strip())), "docx", images=images)


def _rank(name: str) -> int:
    return next(i for i, p in enumerate(_ORDER) if name.startswith(f"word/{p}"))


def _read_part(z: zipfile.ZipFile, info: zipfile.ZipInfo) -> bytes:
    with z.open(info) as fh:
        part = fh.read(MAX_PART_BYTES + 1)  # the size in the header can lie
    if len(part) > MAX_PART_BYTES:
        raise DocumentError("the Word file unpacks to more than the size limit")
    return part


class _NoDoctype(ElementTree.TreeBuilder):
    def doctype(self, *_: object) -> None:  # entities are the way to attack an XML reader
        raise DocumentError("the Word file is damaged, protected or in an old format")


def _part_text(xml: bytes) -> str:
    root = ElementTree.fromstring(xml, ElementTree.XMLParser(target=_NoDoctype()))
    return "".join(_walk(root))


# Left out: tracked deletions, field codes, and the second copy Word keeps of a text box.
_SKIP = frozenset({"del", "moveFrom", "delText", "instrText", "delInstrText", "Fallback"})
_FIXED = {"tab": "\t", "br": "\n", "cr": "\n", "noBreakHyphen": "-", "softHyphen": ""}


def _walk(root: ElementTree.Element) -> Iterator[str]:
    """Text in document order. An explicit stack: a hostile file can nest deeper than
    Python's recursion limit."""
    stack: list[ElementTree.Element | str] = [root]
    while stack:
        node = stack.pop()
        if isinstance(node, str):
            yield node
            continue
        tag = node.tag.rsplit("}", 1)[-1] if isinstance(node.tag, str) else ""
        if tag in _SKIP or tag in ("pPr", "rPr", "tabs"):  # "tabs" holds tab stops, not tabs
            continue
        if tag == "t":  # w:t, and m:t in formulas
            yield node.text or ""
        elif tag in _FIXED:
            yield _FIXED[tag]
        elif tag == "tc":  # a cell is one line, so a row stays "label <tab> value"
            yield " ".join("".join(_cell(node)).split()) + "\t"
        else:
            if tag == "txbxContent":
                yield "\n"
            if tag in ("p", "tr"):
                stack.append("\n")
            stack.extend(reversed(node))


def _cell(cell: ElementTree.Element) -> Iterator[str]:
    for child in cell:
        yield from _walk(child)
        yield " "


# ------------------------------------------------------------------ PDF
def _pdf(data: bytes) -> Extracted:
    try:
        import pypdfium2 as pdfium
        import pypdfium2.raw as raw
    except ImportError:
        raise DocumentError("PDF needs pypdfium2: uv sync --group documents") from None
    with _pdfium:
        try:
            pdf = pdfium.PdfDocument(data)
        except pdfium.PdfiumError:
            raise DocumentError("the PDF is damaged or has a password") from None
        try:
            if len(pdf) > MAX_PAGES:
                raise DocumentError(f"the PDF has more than {MAX_PAGES} pages")
            texts, images = [], 0
            for page in pdf:
                textpage = page.get_textpage()
                # U+FFFE marks a word split by a hyphen at the end of a line.
                texts.append(_unwrap(textpage.get_text_bounded().replace("\ufffe", "-")))
                images += sum(1 for _ in page.get_objects([raw.FPDF_PAGEOBJ_IMAGE], max_depth=5))
                textpage.close()
                page.close()
        except pdfium.PdfiumError:
            raise DocumentError("a page of the PDF cannot be read") from None
        finally:
            pdf.close()
    return Extracted(
        _clean("\n\n".join(texts)),
        "pdf",
        pages=len(texts),
        pages_without_text=sum(not t.strip() for t in texts),
        images=images,
    )


def _unwrap(page: str) -> str:
    """Join lines that the page width broke, so a name is not split between two lines.

    A line at least 70% as long as the page's longest one was probably broken by the margin.
    A line that starts with a label ("Name:") always stays on its own."""
    lines = page.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    full = 0.7 * max(len(line) for line in lines)
    out = [lines[0]]
    for before, line in pairwise(lines):
        wrapped = before.strip() and line.strip() and len(before) >= max(full, 40)
        if wrapped and not _LABEL.match(line):
            out[-1] = f"{out[-1].rstrip()} {line.lstrip()}"
        else:
            out.append(line)
    return "\n".join(out)


# ------------------------------------------------------------------ writing
_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_PKG = "http://schemas.openxmlformats.org/package/2006"
_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
_MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"


def write_docx(text: str) -> bytes:
    """A plain new Word file, one paragraph per line, with no properties at all."""
    lines = []
    for line in text.split("\n"):
        runs = "<w:tab/>".join(
            f'<w:t xml:space="preserve">{escape(piece)}</w:t>' if piece else ""
            for piece in line.split("\t")
        )
        lines.append(f"<w:p><w:r>{runs}</w:r></w:p>")
    parts = {
        "[Content_Types].xml": f'{_HEAD}<Types xmlns="{_PKG}/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f'<Override PartName="/word/document.xml" ContentType="{_MAIN}"/></Types>',
        "_rels/.rels": f'{_HEAD}<Relationships xmlns="{_PKG}/relationships">'
        f'<Relationship Id="rId1" Type="{_REL}" Target="word/document.xml"/></Relationships>',
        "word/document.xml": f'{_HEAD}<w:document xmlns:w="{_W}"><w:body>'
        + "".join(lines)
        + "</w:body></w:document>",
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in parts.items():
            z.writestr(zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0)), content, zipfile.ZIP_DEFLATED)
    return out.getvalue()

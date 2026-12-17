"""Reads the text of an uploaded CV. The type comes from the file's own bytes, not from its name."""
import io
import zipfile

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader

MAX_BYTES = 4 * 1024 * 1024   # Vercel refuses requests over 4.5 MB
MAX_UNPACKED = 40 * 1024 * 1024


class Unreadable(Exception):
    pass


def _docx(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
            raise Unreadable("This Word file is too large to read.")
    out = []
    for block in Document(io.BytesIO(data)).iter_inner_content():
        if isinstance(block, Paragraph):
            bullet = block.style is not None and "List" in (block.style.name or "")
            out += [("- " if bullet and x.strip() else "") + x for x in block.text.splitlines()]
        elif isinstance(block, Table):
            out += [", ".join(dict.fromkeys(c.text.strip() for c in row.cells if c.text.strip())) for row in block.rows]
    return "\n".join(out)


def _pdf(data):
    pages = PdfReader(io.BytesIO(data)).pages
    if len(pages) > 20:
        raise Unreadable("This PDF has more than 20 pages.")
    return "\n".join(p.extract_text() or "" for p in pages)


def read_text(data):
    if not data:
        raise Unreadable("Choose a CV file first.")
    try:
        if data.startswith(b"%PDF"):
            text = _pdf(data)
        elif data.startswith(b"PK"):
            text = _docx(data)
        else:
            text = data.decode("utf-8-sig")
            if "\0" in text:
                raise ValueError
    except Unreadable:
        raise
    except Exception:
        raise Unreadable("This file could not be read. Use a Word (.docx), PDF or plain text CV.") from None
    if len(text.split()) < 5:
        raise Unreadable("No text was found. A scanned CV has to be typed in by hand.")
    return text

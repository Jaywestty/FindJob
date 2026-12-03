"""CV file -> plain text, entirely local (PDF, DOCX, TXT/MD).

Scanned/image-only PDFs have no text layer; they come back (nearly) empty
and the caller reports that rather than guessing (no OCR dependency).
"""
from __future__ import annotations

import io
from pathlib import Path

SUPPORTED = (".pdf", ".docx", ".txt", ".md")


class CVReadError(ValueError):
    """The CV could not be turned into usable text."""


def read_cv_bytes(data: bytes, filename: str) -> str:
    suffix = Path(filename or "").suffix.lower()
    if suffix == ".pdf":
        text = _pdf_text(data)
    elif suffix == ".docx":
        text = _docx_text(data)
    elif suffix in (".txt", ".md"):
        text = data.decode("utf-8", errors="replace")
    else:
        raise CVReadError(f"Unsupported CV type {suffix or '(none)'}; "
                          f"use one of {', '.join(SUPPORTED)}")
    text = text.replace("\x00", "").strip()
    if len(text) < 200:
        raise CVReadError(
            "Could not read enough text from the CV "
            f"({len(text)} characters). If it is a scanned PDF, export it "
            "again with selectable text, or save it as .docx/.txt.")
    return text


def read_cv(path: str | Path) -> str:
    p = Path(path)
    if not p.is_file():
        raise CVReadError(f"CV file not found: {p}")
    return read_cv_bytes(p.read_bytes(), p.name)


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader
    try:
        reader = PdfReader(io.BytesIO(data))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception as exc:  # noqa: BLE001  # pypdf raises many types
        raise CVReadError(f"Could not read PDF: {exc}") from exc


def _docx_text(data: bytes) -> str:
    import docx
    try:
        doc = docx.Document(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001
        raise CVReadError(f"Could not read DOCX: {exc}") from exc
    parts = [p.text for p in doc.paragraphs]
    # Many CV templates put skills/experience inside tables.
    for table in doc.tables:
        for row in table.rows:
            parts.append(" | ".join(c.text for c in row.cells))
    return "\n".join(parts)

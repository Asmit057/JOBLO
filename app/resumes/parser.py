"""Plain-text extraction from PDF and DOCX resumes (read-only: the file is never modified)."""

import io
import logging
import re

import docx
import pdfplumber

from app.resumes.service import DOCX_TYPE, PDF_TYPE

MAX_PDF_PAGES = 20

logging.getLogger("pdfminer").setLevel(logging.ERROR)


class TextExtractionError(Exception):
    pass


def _normalise(text: str) -> str:
    text = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r"\n\s*\n\s*\n+", "\n\n", text)
    return "\n".join(line.strip() for line in text.split("\n")).strip()


def _pdf_text(content: bytes) -> str:
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        return "\n".join((page.extract_text() or "") for page in pdf.pages[:MAX_PDF_PAGES])


def _docx_text(content: bytes) -> str:
    document = docx.Document(io.BytesIO(content))
    parts = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text for cell in row.cells))
    return "\n".join(parts)


def extract_text(content: bytes, content_type: str) -> str:
    try:
        if content_type == PDF_TYPE:
            raw = _pdf_text(content)
        elif content_type == DOCX_TYPE:
            raw = _docx_text(content)
        else:
            raise TextExtractionError(f"Unsupported content type: {content_type}")
    except TextExtractionError:
        raise
    except Exception as exc:  # noqa: BLE001 - parser libraries raise many exception types
        raise TextExtractionError(f"Could not read the document: {type(exc).__name__}") from exc
    return _normalise(raw)

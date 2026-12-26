"""Convert digital (or OCR-ed) PDF to editable DOCX with bullet cleanup."""

from __future__ import annotations

import re
from pathlib import Path

_SYMBOL_BULLET_MAP = {
    "\uf0a7": "▪",  # Wingdings square bullet
    "\uf0b7": "•",  # Symbol round bullet
    "\uf076": "❖",  # Wingdings diamond bullet
    "\uf0d8": "➢",  # Wingdings arrow bullet
    "\uf0fc": "✓",  # Wingdings checkmark
}


def cleanup_docx_bullets(docx_path: Path) -> None:
    """Fix common Wingdings/Symbol font bullet artifacts after pdf2docx conversion."""
    from docx import Document

    doc = Document(docx_path)
    changed = False
    section_bullet_re = re.compile(r"(^|\n)([ \t]*)§(?=\s|$)")

    def _clean_paragraphs(paragraphs) -> None:
        nonlocal changed
        for para in paragraphs:
            at_line_start = True
            for run in para.runs:
                text = run.text
                if not text:
                    continue
                new_text = text
                for bad, good in _SYMBOL_BULLET_MAP.items():
                    if bad in new_text:
                        new_text = new_text.replace(bad, good)
                if at_line_start:
                    new_text = section_bullet_re.sub(r"\1\2▪", new_text)
                elif "\n" in new_text:
                    new_text = re.sub(r"\n([ \t]*)§(?=\s|$)", r"\n\1▪", new_text)

                if new_text != text:
                    run.text = new_text
                    changed = True

                if "\n" in new_text:
                    at_line_start = new_text.rsplit("\n", 1)[-1].strip() == ""
                elif new_text.strip():
                    at_line_start = False

    _clean_paragraphs(doc.paragraphs)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                _clean_paragraphs(cell.paragraphs)

    if changed:
        doc.save(docx_path)


def convert(pdf_path: Path, dest: Path) -> list[Path]:
    from pdf2docx import Converter

    cv = Converter(str(pdf_path))
    try:
        cv.convert(str(dest), parse_stream_table=False)
    finally:
        cv.close()
    return [dest]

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

_WINGDINGS_ASCII_MAP = {
    "§": "▪",
    "n": "▪",
    "l": "▪",
    "q": "▪",
    "v": "❖",
    "ü": "✓",
}

_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _run_font_name(run) -> str:
    """Return the effective font name of a python-docx run (falling back to XML rFonts)."""
    if run.font.name:
        return run.font.name
    rPr = run._r.find(f"{_W_NS}rPr")
    if rPr is not None:
        rFonts = rPr.find(f"{_W_NS}rFonts")
        if rFonts is not None:
            return (
                rFonts.get(f"{_W_NS}ascii")
                or rFonts.get(f"{_W_NS}hAnsi")
                or rFonts.get(f"{_W_NS}cs")
                or ""
            )
    return ""


def _next_nonempty_run(runs, start_idx: int):
    for j in range(start_idx + 1, len(runs)):
        if runs[j].text:
            return runs[j]
    return None


def cleanup_docx_bullets(docx_path: Path) -> None:
    """Fix common Wingdings/Symbol/Courier font bullet artifacts after pdf2docx conversion."""
    from docx import Document

    doc = Document(docx_path)
    changed = False
    section_bullet_re = re.compile(r"(^|\n)([ \t]*)§(?=\s|$)")

    def _clean_paragraphs(paragraphs) -> None:
        nonlocal changed
        for para in paragraphs:
            runs = list(para.runs)
            at_line_start = True
            at_bullet_pos = True
            for idx, run in enumerate(runs):
                text = run.text
                if not text:
                    continue

                new_text = text
                converted_bullet = False
                font_name = _run_font_name(run)
                font_low = font_name.lower()
                stripped = text.strip()
                next_run = _next_nonempty_run(runs, idx)

                # 1. Font-aware bullet glyphs (Courier 'o', Wingdings/Symbol ASCII bullets)
                if at_bullet_pos and stripped == "o" and "courier" in font_low:
                    next_font = _run_font_name(next_run) if next_run is not None else ""
                    if next_run is not None and "courier" not in next_font.lower():
                        leading = text[: len(text) - len(text.lstrip())]
                        trailing = text[len(text.rstrip()) :]
                        new_text = f"{leading}○{trailing}"
                        run.font.name = next_font or "Liberation Sans"
                        converted_bullet = True
                        changed = True
                elif at_bullet_pos and "wingdings" in font_low and stripped in _WINGDINGS_ASCII_MAP:
                    leading = text[: len(text) - len(text.lstrip())]
                    trailing = text[len(text.rstrip()) :]
                    next_font = _run_font_name(next_run) if next_run is not None else ""
                    new_text = f"{leading}{_WINGDINGS_ASCII_MAP[stripped]}{trailing}"
                    run.font.name = (
                        next_font if next_font and "wingdings" not in next_font.lower() else "Liberation Sans"
                    )
                    converted_bullet = True
                    changed = True
                elif at_bullet_pos and "symbol" in font_low and stripped == "·":
                    leading = text[: len(text) - len(text.lstrip())]
                    trailing = text[len(text.rstrip()) :]
                    new_text = f"{leading}•{trailing}"
                    converted_bullet = True
                    changed = True

                # 2. Private-use Unicode bullets & line-start section-sign bullets
                if not converted_bullet:
                    for bad, good in _SYMBOL_BULLET_MAP.items():
                        if bad in new_text:
                            new_text = new_text.replace(bad, good)
                            converted_bullet = True
                    if at_line_start:
                        new_text = section_bullet_re.sub(r"\1\2▪", new_text)
                    elif "\n" in new_text:
                        new_text = re.sub(r"\n([ \t]*)§(?=\s|$)", r"\n\1▪", new_text)

                # 3. Restore missing separator when pdf2docx dropped the space after a bullet
                if (
                    converted_bullet
                    and next_run is not None
                    and not new_text.endswith((" ", "\t", "\n"))
                    and not next_run.text.startswith((" ", "\t", "\n"))
                ):
                    new_text += "  "

                if new_text != text:
                    run.text = new_text
                    changed = True

                if "\n" in new_text:
                    tail = new_text.rsplit("\n", 1)[-1]
                    at_line_start = tail.strip() == ""
                    at_bullet_pos = tail.strip() == ""
                elif new_text.strip() == "":
                    if "\t" in new_text:
                        at_bullet_pos = True
                else:
                    at_line_start = False
                    at_bullet_pos = False

    _clean_paragraphs(doc.paragraphs)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                _clean_paragraphs(cell.paragraphs)

    if changed:
        doc.save(docx_path)


def convert(pdf_path: Path, dest: Path) -> list[Path]:
    import tempfile
    import pymupdf
    from pdf2docx import Converter

    src_for_cv = pdf_path
    with tempfile.TemporaryDirectory(prefix="pdf2docx_") as td:
        doc = pymupdf.open(pdf_path)
        try:
            has_widgets_or_annots = any(page.first_widget or page.first_annot for page in doc)
            if has_widgets_or_annots:
                baked = Path(td) / f"{pdf_path.stem}_baked.pdf"
                doc.bake(annots=True, widgets=True)
                doc.save(str(baked))
                src_for_cv = baked
        finally:
            doc.close()

        cv = Converter(str(src_for_cv))
        try:
            cv.convert(str(dest), parse_stream_table=False)
        finally:
            cv.close()
    return [dest]

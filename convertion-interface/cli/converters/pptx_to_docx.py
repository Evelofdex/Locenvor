"""Extract slide titles, text, tables, and speaker notes from PPTX into DOCX."""

from __future__ import annotations

from pathlib import Path


def convert(src: Path, dest: Path) -> list[Path]:
    from docx import Document
    from pptx import Presentation

    prs = Presentation(src)
    doc = Document()

    for idx, slide in enumerate(prs.slides, start=1):
        title_text = ""
        if slide.shapes.title and slide.shapes.title.text.strip():
            title_text = slide.shapes.title.text.strip()
        doc.add_heading(title_text or f"Slide {idx}", level=1)

        for shape in slide.shapes:
            if shape == slide.shapes.title:
                continue
            if shape.has_text_frame:
                for p in shape.text_frame.paragraphs:
                    if p.text.strip():
                        doc.add_paragraph(p.text.strip())
            if shape.has_table:
                tbl = shape.table
                rows, cols = len(tbl.rows), len(tbl.columns)
                w_tbl = doc.add_table(rows=rows, cols=cols)
                w_tbl.style = "Table Grid"
                for r in range(rows):
                    for c in range(cols):
                        w_tbl.cell(r, c).text = tbl.cell(r, c).text.strip()

        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                doc.add_paragraph(f"Speaker Notes: {notes}")

    doc.save(dest)
    return [dest]

"""Extract slide tables and text from PPTX into XLSX via python-pptx + openpyxl."""

from __future__ import annotations

from pathlib import Path


def convert(src: Path, dest: Path) -> list[Path]:
    import openpyxl
    from pptx import Presentation

    prs = Presentation(src)
    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    for idx, slide in enumerate(prs.slides, start=1):
        ws = wb.create_sheet(title=f"Slide_{idx}")
        for shape in slide.shapes:
            if shape.has_table:
                for row in shape.table.rows:
                    ws.append([cell.text.strip() for cell in row.cells])
                ws.append([])
            elif shape.has_text_frame:
                for p in shape.text_frame.paragraphs:
                    if p.text.strip():
                        ws.append([p.text.strip()])

    if not wb.sheetnames:
        wb.create_sheet(title="Sheet1")

    wb.save(dest)
    return [dest]

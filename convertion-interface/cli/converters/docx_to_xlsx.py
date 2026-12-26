"""Extract tables (or paragraphs) from DOCX into XLSX via python-docx + openpyxl."""

from __future__ import annotations

from pathlib import Path


def convert(src: Path, dest: Path) -> list[Path]:
    from docx import Document
    import openpyxl

    doc = Document(src)
    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    for idx, table in enumerate(doc.tables, start=1):
        ws = wb.create_sheet(title=f"Table_{idx}")
        for row in table.rows:
            ws.append([cell.text.strip() for cell in row.cells])

    if not wb.sheetnames:
        ws = wb.create_sheet(title="Document_Text")
        for para in doc.paragraphs:
            if para.text.strip():
                ws.append([para.text.strip()])

    if not wb.sheetnames:
        wb.create_sheet(title="Sheet1")

    wb.save(dest)
    return [dest]

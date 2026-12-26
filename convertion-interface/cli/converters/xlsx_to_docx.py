"""Build formatted Word tables from XLSX sheets via openpyxl + python-docx."""

from __future__ import annotations

from pathlib import Path


def convert(src: Path, dest: Path) -> list[Path]:
    from docx import Document
    import openpyxl

    wb = openpyxl.load_workbook(src, data_only=True)
    doc = Document()

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        rows = list(ws.iter_rows(values_only=True))
        while rows and all(c is None or str(c).strip() == "" for c in rows[-1]):
            rows.pop()

        doc.add_heading(sheet_name, level=1)
        if not rows:
            doc.add_paragraph("(Empty sheet)")
            continue

        max_cols = max(len(r) for r in rows)
        if max_cols == 0:
            continue

        table = doc.add_table(rows=len(rows), cols=max_cols)
        table.style = "Table Grid"
        for r_idx, row in enumerate(rows):
            for c_idx in range(max_cols):
                val = row[c_idx] if c_idx < len(row) else None
                table.cell(r_idx, c_idx).text = "" if val is None else str(val)

    doc.save(dest)
    return [dest]

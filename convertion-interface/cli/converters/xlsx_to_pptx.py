"""Create PowerPoint table slides from XLSX sheets via openpyxl + python-pptx."""

from __future__ import annotations

from pathlib import Path


def convert(src: Path, dest: Path) -> list[Path]:
    import openpyxl
    from pptx import Presentation
    from pptx.util import Inches, Pt

    wb = openpyxl.load_workbook(src, data_only=True)
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    title_only_layout = prs.slide_layouts[5]

    max_rows_per_slide = 15

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        rows = list(ws.iter_rows(values_only=True))
        while rows and all(c is None or str(c).strip() == "" for c in rows[-1]):
            rows.pop()
        if not rows:
            slide = prs.slides.add_slide(title_only_layout)
            slide.shapes.title.text = f"{sheet_name} (Empty)"
            continue

        max_cols = min(12, max(len(r) for r in rows))
        for chunk_start in range(0, len(rows), max_rows_per_slide):
            chunk = rows[chunk_start : chunk_start + max_rows_per_slide]
            slide = prs.slides.add_slide(title_only_layout)
            suffix = (
                ""
                if chunk_start == 0
                else f" (rows {chunk_start + 1}-{chunk_start + len(chunk)})"
            )
            slide.shapes.title.text = f"{sheet_name}{suffix}"

            table_shape = slide.shapes.add_table(
                len(chunk), max_cols, Inches(0.5), Inches(1.4), Inches(12.3), Inches(5.6)
            )
            tbl = table_shape.table
            for r_idx, row in enumerate(chunk):
                for c_idx in range(max_cols):
                    val = row[c_idx] if c_idx < len(row) else None
                    cell = tbl.cell(r_idx, c_idx)
                    cell.text = "" if val is None else str(val)
                    for p in cell.text_frame.paragraphs:
                        p.font.size = Pt(11)

    prs.save(dest)
    return [dest]

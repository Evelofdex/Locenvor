"""Convert PDF (digital or scanned) to XLSX."""

from __future__ import annotations

from pathlib import Path

from converters.common import extracted_table_rows


def convert(pdf_path: Path, dest: Path, is_scanned: bool) -> list[Path]:
    import openpyxl
    import pdfplumber

    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    if is_scanned:
        from img2table.document import PDF as Img2TablePDF
        from img2table.ocr import TesseractOCR

        ocr = TesseractOCR(lang="eng")
        doc = Img2TablePDF(src=str(pdf_path))
        extracted = doc.extract_tables(ocr=ocr, implicit_rows=True, borderless_tables=True)
        sheet_idx = 1
        for page_num, tables in extracted.items():
            for table in tables:
                ws = wb.create_sheet(title=f"Page{page_num + 1}_T{sheet_idx}")
                for row in extracted_table_rows(table):
                    ws.append(row)
                sheet_idx += 1
        if not wb.sheetnames:
            import pymupdf
            import pytesseract
            from PIL import Image

            pdf = pymupdf.open(pdf_path)
            try:
                for i, page in enumerate(pdf, start=1):
                    ws = wb.create_sheet(title=f"Page_{i}")
                    pix = page.get_pixmap(dpi=200, alpha=False)
                    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    text = pytesseract.image_to_string(img, lang="eng")
                    for line in text.splitlines():
                        if line.strip():
                            ws.append([line.strip()])
            finally:
                pdf.close()
    else:
        with pdfplumber.open(pdf_path) as pdf:
            table_num = 0
            for page_idx, page in enumerate(pdf.pages, start=1):
                tables = page.extract_tables() or []
                for table in tables:
                    table_num += 1
                    ws = wb.create_sheet(title=f"P{page_idx}_Table{table_num}")
                    for row in table:
                        ws.append(["" if cell is None else str(cell).strip() for cell in row])
            if not wb.sheetnames:
                for page_idx, page in enumerate(pdf.pages, start=1):
                    ws = wb.create_sheet(title=f"Page_{page_idx}")
                    text = page.extract_text() or ""
                    for line in text.splitlines():
                        if line.strip():
                            ws.append([line.strip()])

    if not wb.sheetnames:
        ws = wb.create_sheet(title="Sheet1")
        ws.append(["(No extractable text or tables found)"])

    wb.save(dest)
    return [dest]

"""Extract tables/text from an image into XLSX via img2table + Tesseract + openpyxl."""

from __future__ import annotations

from pathlib import Path

from converters.common import extracted_table_rows


def convert(src: Path, dest: Path) -> list[Path]:
    import openpyxl
    import pytesseract
    from img2table.document import Image as Img2TableImage
    from img2table.ocr import TesseractOCR
    from PIL import Image

    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    ocr = TesseractOCR(lang="eng")
    img_doc = Img2TableImage(src=str(src))
    tables = img_doc.extract_tables(ocr=ocr, implicit_rows=True, borderless_tables=True)

    for idx, table in enumerate(tables, start=1):
        ws = wb.create_sheet(title=f"Table_{idx}")
        for row in extracted_table_rows(table):
            ws.append(row)

    if not wb.sheetnames:
        ws = wb.create_sheet(title="OCR_Text")
        with Image.open(src) as img:
            text = pytesseract.image_to_string(img, lang="eng")
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if lines:
            for line in lines:
                ws.append([line])
        else:
            ws.append(["(No tables or text detected via OCR)"])

    wb.save(dest)
    return [dest]

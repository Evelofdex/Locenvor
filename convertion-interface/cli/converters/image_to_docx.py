"""Convert an image into a DOCX (via Tesseract OCR or direct image embed)."""

from __future__ import annotations

from pathlib import Path


def convert(src: Path, dest: Path, mode: str = "ocr") -> list[Path]:
    from docx import Document
    from docx.shared import Inches
    from PIL import Image
    import pytesseract

    doc = Document()
    if mode == "embed":
        with Image.open(src) as img:
            w, _ = img.size
        width_in = min(6.2, w / 96.0) if w > 0 else 6.0
        doc.add_picture(str(src), width=Inches(max(1.5, width_in)))
    else:
        with Image.open(src) as img:
            text = pytesseract.image_to_string(img, lang="eng").strip()
        if text:
            for block in text.split("\n\n"):
                cleaned = " ".join(line.strip() for line in block.splitlines() if line.strip())
                if cleaned:
                    doc.add_paragraph(cleaned)
        else:
            doc.add_paragraph("(No text detected via OCR; original image embedded below.)")
            doc.add_picture(str(src), width=Inches(6.0))

    doc.save(dest)
    return [dest]

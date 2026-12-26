"""Chained/recursive conversion router calling dedicated converter modules."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from converters import (
    common,
    docx_to_pptx,
    docx_to_xlsx,
    image_to_docx,
    image_to_image,
    image_to_pdf,
    image_to_pptx,
    image_to_xlsx,
    pdf_to_docx,
    pdf_to_image,
    pdf_to_pptx,
    pdf_to_xlsx,
    pptx_to_docx,
    pptx_to_xlsx,
    xlsx_to_docx,
    xlsx_to_pptx,
)
from formats import ext_group
from ui import StepRunner


def convert_file(
    src: Path,
    target_ext: str,
    dest: Path,
    runner: StepRunner,
    image_docx_mode: str = "ocr",
) -> list[Path]:
    """
    Route any supported source file to any supported target format, running
    each intermediate/chained step one by one via StepRunner.
    """
    src_ext = src.suffix.lower()
    target_ext = target_ext.lower()
    src_group = ext_group(src_ext)
    target_group = ext_group(target_ext)

    dest.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="docconv_") as tmp_str:
        tmp_dir = Path(tmp_str)
        lo_profile = tmp_dir / "lo_profile"
        lo_profile.mkdir()

        runner.run(f"Validating input ({src.name})", lambda: src.is_file())

        # 1. Image -> Image
        if src_group == "image" and target_group == "image":
            return runner.run(
                f"Converting image {src_ext.upper()} -> {target_ext.upper()} via Pillow",
                lambda: image_to_image.convert(src, dest, target_ext),
            )

        # 2. Image -> PDF
        if src_group == "image" and target_group == "pdf":
            return runner.run(
                "Wrapping image into PDF via img2pdf",
                lambda: image_to_pdf.convert(src, dest, tmp_dir),
            )

        # 3. Image -> Office
        if src_group == "image" and target_group == "word":
            step_label = (
                "Embedding image into DOCX via python-docx"
                if image_docx_mode == "embed"
                else "Running Tesseract OCR and building DOCX"
            )
            return runner.run(
                step_label,
                lambda: image_to_docx.convert(src, dest, image_docx_mode),
            )

        if src_group == "image" and target_group == "powerpoint":
            return runner.run(
                "Placing image onto slide via python-pptx",
                lambda: image_to_pptx.convert(src, dest),
            )

        if src_group == "image" and target_group == "excel":
            return runner.run(
                "Detecting table/text with img2table + Tesseract -> XLSX",
                lambda: image_to_xlsx.convert(src, dest),
            )

        # 4. Office -> PDF (direct via LibreOffice, handles legacy .doc/.xls/.ppt too)
        if src_group in {"word", "excel", "powerpoint"} and target_group == "pdf":
            produced = runner.run(
                f"Rendering {src_ext.upper()} to PDF via LibreOffice",
                lambda: common.libreoffice_convert(src, "pdf", tmp_dir, lo_profile),
            )
            runner.run("Saving output PDF", lambda: shutil.move(str(produced), str(dest)))
            return [dest]

        # 5. Office -> Image (chained: Office -> PDF -> Image)
        if src_group in {"word", "excel", "powerpoint"} and target_group == "image":
            mid_pdf = runner.run(
                f"Rendering {src_ext.upper()} to intermediate PDF via LibreOffice",
                lambda: common.libreoffice_convert(src, "pdf", tmp_dir, lo_profile),
            )
            return runner.run(
                f"Rasterizing PDF pages to {target_ext.upper()} via PyMuPDF",
                lambda: pdf_to_image.convert(mid_pdf, dest, target_ext),
            )

        # 6. PDF -> Image
        if src_group == "pdf" and target_group == "image":
            return runner.run(
                f"Rasterizing PDF pages to {target_ext.upper()} via PyMuPDF",
                lambda: pdf_to_image.convert(src, dest, target_ext),
            )

        # 7. PDF -> DOCX (chained OCR if scanned -> pdf2docx editable text + bullet cleanup)
        if src_group == "pdf" and target_group == "word":
            has_text = runner.run(
                "Inspecting PDF text layer via PyMuPDF",
                lambda: common.pdf_has_text(src),
            )
            work_pdf = src
            if not has_text:
                ocr_out = tmp_dir / f"{src.stem}_ocr.pdf"
                work_pdf = runner.run(
                    "Scanned PDF detected — running OCRmyPDF + Tesseract",
                    lambda: common.ocr_pdf(src, ocr_out),
                )
            runner.run(
                "Reconstructing DOCX layout via pdf2docx",
                lambda: pdf_to_docx.convert(work_pdf, dest),
            )
            runner.run(
                "Cleaning up symbol bullets via python-docx",
                lambda: pdf_to_docx.cleanup_docx_bullets(dest),
            )
            return [dest]

        # 8. PDF -> XLSX
        if src_group == "pdf" and target_group == "excel":
            has_text = runner.run(
                "Inspecting PDF text layer via PyMuPDF",
                lambda: common.pdf_has_text(src),
            )
            label = (
                "Extracting tables via pdfplumber -> openpyxl"
                if has_text
                else "Scanned PDF detected — extracting tables via img2table + Tesseract"
            )
            return runner.run(
                label,
                lambda: pdf_to_xlsx.convert(src, dest, is_scanned=not has_text),
            )

        # 9. PDF -> PPTX
        if src_group == "pdf" and target_group == "powerpoint":
            return runner.run(
                "Rendering PDF pages into PPTX slides via PyMuPDF + python-pptx",
                lambda: pdf_to_pptx.convert(src, dest, tmp_dir),
            )

        # 10. Office <-> Office (normalize legacy .doc/.xls/.ppt first if needed)
        work_src = src
        if src_ext == ".doc":
            work_src = runner.run(
                "Upgrading legacy .DOC to .DOCX via LibreOffice",
                lambda: common.libreoffice_convert(src, "docx", tmp_dir, lo_profile),
            )
            if target_ext == ".docx":
                runner.run("Saving output DOCX", lambda: shutil.move(str(work_src), str(dest)))
                return [dest]
        elif src_ext == ".xls":
            work_src = runner.run(
                "Upgrading legacy .XLS to .XLSX via LibreOffice",
                lambda: common.libreoffice_convert(src, "xlsx", tmp_dir, lo_profile),
            )
            if target_ext == ".xlsx":
                runner.run("Saving output XLSX", lambda: shutil.move(str(work_src), str(dest)))
                return [dest]
        elif src_ext == ".ppt":
            work_src = runner.run(
                "Upgrading legacy .PPT to .PPTX via LibreOffice",
                lambda: common.libreoffice_convert(src, "pptx", tmp_dir, lo_profile),
            )
            if target_ext == ".pptx":
                runner.run("Saving output PPTX", lambda: shutil.move(str(work_src), str(dest)))
                return [dest]

        if src_group == "word" and target_group == "excel":
            return runner.run(
                "Extracting tables/text from DOCX -> XLSX",
                lambda: docx_to_xlsx.convert(work_src, dest),
            )
        if src_group == "excel" and target_group == "word":
            return runner.run(
                "Building formatted DOCX tables from XLSX",
                lambda: xlsx_to_docx.convert(work_src, dest),
            )
        if src_group == "word" and target_group == "powerpoint":
            return runner.run(
                "Generating PPTX slides from DOCX sections",
                lambda: docx_to_pptx.convert(work_src, dest),
            )
        if src_group == "powerpoint" and target_group == "word":
            return runner.run(
                "Extracting slide text/tables/notes from PPTX -> DOCX",
                lambda: pptx_to_docx.convert(work_src, dest),
            )
        if src_group == "excel" and target_group == "powerpoint":
            return runner.run(
                "Creating PPTX table slides from XLSX sheets",
                lambda: xlsx_to_pptx.convert(work_src, dest),
            )
        if src_group == "powerpoint" and target_group == "excel":
            return runner.run(
                "Extracting slide tables/text from PPTX -> XLSX",
                lambda: pptx_to_xlsx.convert(work_src, dest),
            )

        raise ValueError(f"Unsupported conversion route: {src_ext} -> {target_ext}")

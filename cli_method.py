#!/usr/bin/env python3
"""
Offline Document Converter - Interactive CLI (v1).

Launched directly by core.py inside .venv once dependencies are verified.
Provides an interactive prompt to:
  1. Choose source file type (Word, Excel, PowerPoint, PDF, Image)
  2. Enter source file location
  3. Choose target conversion format
  4. Watch each step of the conversion pipeline execute one by one with a
     left-side loading animation.
"""

from __future__ import annotations

import contextlib
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, TypeVar

# Silence noisy third-party deprecation/info logs so terminal animations stay clean
warnings.filterwarnings("ignore", category=FutureWarning)
logging.getLogger().setLevel(logging.ERROR)

T = TypeVar("T")


# --- Terminal formatting & spinner ---

USE_COLOR = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None
IS_TTY = sys.stdout.isatty()


def _color(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if USE_COLOR else text


def green(text: str) -> str:
    return _color(text, "32")


def red(text: str) -> str:
    return _color(text, "31")


def yellow(text: str) -> str:
    return _color(text, "33")


def cyan(text: str) -> str:
    return _color(text, "36")


def bold(text: str) -> str:
    return _color(text, "1")


def dim(text: str) -> str:
    return _color(text, "2")


@contextlib.contextmanager
def _silence_fds():
    """Redirect OS-level stdout/stderr (fd 1 & 2) to devnull, yielding a live stdout writer."""
    sys.stdout.flush()
    sys.stderr.flush()
    saved_out = os.dup(1)
    saved_err = os.dup(2)
    live_out = os.fdopen(os.dup(saved_out), "w", encoding=sys.stdout.encoding or "utf-8", buffering=1)
    devnull_fd = os.open(os.devnull, os.O_WRONLY)
    try:
        os.dup2(devnull_fd, 1)
        os.dup2(devnull_fd, 2)
        yield live_out
    finally:
        os.dup2(saved_out, 1)
        os.dup2(saved_err, 2)
        os.close(devnull_fd)
        os.close(saved_out)
        os.close(saved_err)
        live_out.close()


class StepRunner:
    """Runs conversion steps one by one with a live loading animation on the left."""

    FRAMES = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")

    def run(self, label: str, fn: Callable[[], T], quiet_libs: bool = True) -> T:
        start = time.perf_counter()
        stop_event = threading.Event()

        def _execute(out_stream) -> T:
            def _spin() -> None:
                idx = 0
                while not stop_event.is_set():
                    frame = self.FRAMES[idx % len(self.FRAMES)]
                    out_stream.write(f"\r\033[K  {cyan(f'[{frame}]')} {label}...")
                    out_stream.flush()
                    idx += 1
                    stop_event.wait(0.08)

            spinner_thread: threading.Thread | None = None
            if IS_TTY:
                spinner_thread = threading.Thread(target=_spin, daemon=True)
                spinner_thread.start()
            else:
                out_stream.write(f"  [..] {label}...\n")
                out_stream.flush()

            try:
                result = fn()
            except Exception as exc:
                stop_event.set()
                if spinner_thread is not None:
                    spinner_thread.join()
                elapsed = time.perf_counter() - start
                line = f"  {red('[FAIL]')} {label}  {dim(f'({elapsed:.2f}s)')}"
                out_stream.write(f"\r\033[K{line}\n" if IS_TTY else f"{line}\n")
                out_stream.flush()
                raise exc

            stop_event.set()
            if spinner_thread is not None:
                spinner_thread.join()

            elapsed = time.perf_counter() - start
            line = f"  {green('[ OK ]')} {label}  {dim(f'({elapsed:.2f}s)')}"
            out_stream.write(f"\r\033[K{line}\n" if IS_TTY else f"{line}\n")
            out_stream.flush()
            return result

        if quiet_libs:
            with _silence_fds() as live_out:
                return _execute(live_out)
        return _execute(sys.stdout)


# --- Format definitions ---

@dataclass(frozen=True)
class SourceGroup:
    key: str
    label: str
    extensions: tuple[str, ...]


@dataclass(frozen=True)
class TargetFormat:
    key: str
    ext: str
    label: str
    group: str


SOURCE_GROUPS: tuple[SourceGroup, ...] = (
    SourceGroup("1", "Word (.docx / .doc)", (".docx", ".doc")),
    SourceGroup("2", "Excel (.xlsx / .xls)", (".xlsx", ".xls")),
    SourceGroup("3", "PowerPoint (.pptx / .ppt)", (".pptx", ".ppt")),
    SourceGroup("4", "PDF (.pdf)", (".pdf",)),
    SourceGroup("5", "Image (.png / .jpg / .webp / .tiff / .bmp)", (".png", ".jpg", ".jpeg", ".webp", ".tiff", ".tif", ".bmp")),
)

TARGET_FORMATS: tuple[TargetFormat, ...] = (
    TargetFormat("1", ".docx", "Word Document (.docx)", "word"),
    TargetFormat("2", ".xlsx", "Excel Spreadsheet (.xlsx)", "excel"),
    TargetFormat("3", ".pptx", "PowerPoint Presentation (.pptx)", "powerpoint"),
    TargetFormat("4", ".pdf", "PDF Document (.pdf)", "pdf"),
    TargetFormat("5", ".png", "PNG Image (.png)", "image"),
    TargetFormat("6", ".jpg", "JPEG Image (.jpg)", "image"),
    TargetFormat("7", ".webp", "WebP Image (.webp)", "image"),
    TargetFormat("8", ".tiff", "TIFF Image (.tiff)", "image"),
    TargetFormat("9", ".bmp", "BMP Image (.bmp)", "image"),
)

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".tiff", ".tif", ".bmp"}
WORD_EXTS = {".docx", ".doc"}
EXCEL_EXTS = {".xlsx", ".xls"}
PPT_EXTS = {".pptx", ".ppt"}


def _ext_group(ext: str) -> str:
    ext = ext.lower()
    if ext in WORD_EXTS:
        return "word"
    if ext in EXCEL_EXTS:
        return "excel"
    if ext in PPT_EXTS:
        return "powerpoint"
    if ext == ".pdf":
        return "pdf"
    if ext in IMAGE_EXTS:
        return "image"
    raise ValueError(f"Unsupported extension: {ext}")


def _pillow_format_name(ext: str) -> str:
    return {
        ".png": "PNG",
        ".jpg": "JPEG",
        ".jpeg": "JPEG",
        ".webp": "WEBP",
        ".tiff": "TIFF",
        ".tif": "TIFF",
        ".bmp": "BMP",
    }[ext.lower()]


def _unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    idx = 1
    while True:
        candidate = path.with_name(f"{stem}_{idx}{suffix}")
        if not candidate.exists():
            return candidate
        idx += 1


# --- Low-level conversion primitives ---

def _libreoffice_convert(src: Path, target_fmt: str, out_dir: Path, profile_dir: Path) -> Path:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise RuntimeError("LibreOffice (soffice) is not installed.")

    cmd = [
        soffice,
        "--headless",
        "--nologo",
        "--nofirststartwizard",
        f"-env:UserInstallation={profile_dir.as_uri()}",
        "--convert-to",
        target_fmt,
        "--outdir",
        str(out_dir),
        str(src),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout).strip()
        raise RuntimeError(f"LibreOffice conversion failed: {err or f'exit {proc.returncode}'}")

    expected = out_dir / f"{src.stem}.{target_fmt}"
    if expected.is_file():
        return expected

    matches = sorted(out_dir.glob(f"*.{target_fmt}"))
    if matches:
        return matches[0]
    raise RuntimeError(f"LibreOffice did not produce a .{target_fmt} output file.")


def _save_pillow_image(img, dest: Path, target_ext: str) -> None:
    from PIL import Image

    fmt = _pillow_format_name(target_ext)
    out_img = img
    if fmt in {"JPEG", "BMP"}:
        if out_img.mode in {"RGBA", "LA", "P"}:
            bg = Image.new("RGB", out_img.size, (255, 255, 255))
            rgba = out_img.convert("RGBA")
            bg.paste(rgba, mask=rgba.split()[-1])
            out_img = bg
        elif out_img.mode != "RGB":
            out_img = out_img.convert("RGB")
    elif out_img.mode == "CMYK" and fmt == "PNG":
        out_img = out_img.convert("RGB")

    save_kwargs = {"quality": 92} if fmt in {"JPEG", "WEBP"} else {}
    out_img.save(dest, format=fmt, **save_kwargs)


def _image_to_image(src: Path, dest: Path, target_ext: str) -> list[Path]:
    from PIL import Image

    with Image.open(src) as img:
        _save_pillow_image(img, dest, target_ext)
    return [dest]


def _image_to_pdf(src: Path, dest: Path, tmp_dir: Path) -> list[Path]:
    import img2pdf
    from PIL import Image

    try:
        with dest.open("wb") as fh:
            fh.write(img2pdf.convert(str(src)))
        return [dest]
    except Exception:
        # img2pdf rejects images with alpha channels; flatten cleanly via Pillow
        flat_path = tmp_dir / f"{src.stem}_flat.jpg"
        with Image.open(src) as img:
            _save_pillow_image(img, flat_path, ".jpg")
        with dest.open("wb") as fh:
            fh.write(img2pdf.convert(str(flat_path)))
        return [dest]


def _pdf_to_images(pdf_path: Path, dest: Path, target_ext: str, dpi: int = 200) -> list[Path]:
    import pymupdf
    from PIL import Image

    doc = pymupdf.open(pdf_path)
    try:
        page_count = len(doc)
        if page_count == 0:
            raise RuntimeError("PDF has no pages.")

        zoom = dpi / 72.0
        matrix = pymupdf.Matrix(zoom, zoom)
        outputs: list[Path] = []

        if page_count == 1:
            pix = doc[0].get_pixmap(matrix=matrix, alpha=False)
            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            _save_pillow_image(img, dest, target_ext)
            outputs.append(dest)
            return outputs

        # Multi-page PDF -> dedicated folder next to dest
        out_folder = _unique_path(dest.parent / f"{dest.stem}_pages")
        out_folder.mkdir(parents=True, exist_ok=True)
        for idx, page in enumerate(doc, start=1):
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            page_path = out_folder / f"page_{idx:03d}{target_ext}"
            _save_pillow_image(img, page_path, target_ext)
            outputs.append(page_path)
        return outputs
    finally:
        doc.close()


def _pdf_has_text(pdf_path: Path) -> bool:
    import pymupdf

    doc = pymupdf.open(pdf_path)
    try:
        for page in doc:
            if page.get_text("text").strip():
                return True
        return False
    finally:
        doc.close()


def _ocr_pdf(pdf_path: Path, out_pdf: Path) -> Path:
    import ocrmypdf

    ocrmypdf.ocr(
        str(pdf_path),
        str(out_pdf),
        language="eng",
        force_ocr=True,
        progress_bar=False,
    )
    return out_pdf


_SYMBOL_BULLET_MAP = {
    "\uf0a7": "▪",  # Wingdings square bullet
    "\uf0b7": "•",  # Symbol round bullet
    "\uf076": "❖",  # Wingdings diamond bullet
    "\uf0d8": "➢",  # Wingdings arrow bullet
    "\uf0fc": "✓",  # Wingdings checkmark
}


def _cleanup_docx_bullets(docx_path: Path) -> None:
    """Fix common Wingdings/Symbol font bullet artifacts after pdf2docx conversion."""
    import re
    from docx import Document

    doc = Document(docx_path)
    changed = False
    section_bullet_re = re.compile(r"(^|\n)([ \t]*)§(?=\s|$)")

    def _clean_paragraphs(paragraphs) -> None:
        nonlocal changed
        for para in paragraphs:
            at_line_start = True
            for run in para.runs:
                text = run.text
                if not text:
                    continue
                new_text = text
                for bad, good in _SYMBOL_BULLET_MAP.items():
                    if bad in new_text:
                        new_text = new_text.replace(bad, good)
                # Leading '§' (U+00A7) used as a bullet when Wingdings maps to Latin-1
                if at_line_start:
                    new_text = section_bullet_re.sub(r"\1\2▪", new_text)
                elif "\n" in new_text:
                    new_text = re.sub(r"\n([ \t]*)§(?=\s|$)", r"\n\1▪", new_text)

                if new_text != text:
                    run.text = new_text
                    changed = True

                if "\n" in new_text:
                    at_line_start = new_text.rsplit("\n", 1)[-1].strip() == ""
                elif new_text.strip():
                    at_line_start = False

    _clean_paragraphs(doc.paragraphs)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                _clean_paragraphs(cell.paragraphs)

    if changed:
        doc.save(docx_path)


def _pdf_to_docx(pdf_path: Path, dest: Path) -> list[Path]:
    from pdf2docx import Converter

    cv = Converter(str(pdf_path))
    try:
        cv.convert(str(dest), parse_stream_table=False)
    finally:
        cv.close()
    return [dest]


def _extracted_table_rows(table) -> list[list[str]]:
    """Extract rows from an img2table ExtractedTable without requiring pandas."""
    rows: list[list[str]] = []
    for row_idx in sorted(table.content.keys()):
        cells = table.content[row_idx]
        rows.append(["" if cell.value is None else str(cell.value).strip() for cell in cells])
    return rows


def _pdf_to_xlsx(pdf_path: Path, dest: Path, is_scanned: bool) -> list[Path]:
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
                for row in _extracted_table_rows(table):
                    ws.append(row)
                sheet_idx += 1
        if not wb.sheetnames:
            # Fallback: OCR text per page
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


def _pdf_to_pptx(pdf_path: Path, dest: Path, tmp_dir: Path, dpi: int = 180) -> list[Path]:
    import pymupdf
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    blank_layout = prs.slide_layouts[6]

    doc = pymupdf.open(pdf_path)
    try:
        if len(doc) == 0:
            raise RuntimeError("PDF has no pages.")

        # Match presentation aspect ratio to first page
        first_rect = doc[0].rect
        if first_rect.width >= first_rect.height:
            prs.slide_width = Inches(13.333)
            prs.slide_height = Inches(7.5)
        else:
            prs.slide_width = Inches(7.5)
            prs.slide_height = Inches(10.0)

        zoom = dpi / 72.0
        matrix = pymupdf.Matrix(zoom, zoom)

        for idx, page in enumerate(doc, start=1):
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            img_path = tmp_dir / f"slide_{idx:03d}.png"
            pix.save(str(img_path))

            slide = prs.slides.add_slide(blank_layout)
            slide_w, slide_h = prs.slide_width, prs.slide_height
            scale = min(slide_w / pix.width, slide_h / pix.height)
            pic_w = int(pix.width * scale)
            pic_h = int(pix.height * scale)
            left = (slide_w - pic_w) // 2
            top = (slide_h - pic_h) // 2
            slide.shapes.add_picture(str(img_path), left, top, width=pic_w, height=pic_h)
    finally:
        doc.close()

    prs.save(dest)
    return [dest]


def _image_to_docx(src: Path, dest: Path, mode: str) -> list[Path]:
    from docx import Document
    from docx.shared import Inches
    from PIL import Image
    import pytesseract

    doc = Document()
    if mode == "embed":
        with Image.open(src) as img:
            w, h = img.size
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


def _image_to_pptx(src: Path, dest: Path) -> list[Path]:
    from PIL import Image
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    slide = prs.slides.add_slide(prs.slide_layouts[6])

    with Image.open(src) as img:
        w, h = img.size

    scale = min(prs.slide_width / w, prs.slide_height / h)
    pic_w = int(w * scale)
    pic_h = int(h * scale)
    left = (prs.slide_width - pic_w) // 2
    top = (prs.slide_height - pic_h) // 2
    slide.shapes.add_picture(str(src), left, top, width=pic_w, height=pic_h)

    prs.save(dest)
    return [dest]


def _image_to_xlsx(src: Path, dest: Path) -> list[Path]:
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
        for row in _extracted_table_rows(table):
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


def _docx_to_xlsx(src: Path, dest: Path) -> list[Path]:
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


def _xlsx_to_docx(src: Path, dest: Path) -> list[Path]:
    from docx import Document
    import openpyxl

    wb = openpyxl.load_workbook(src, data_only=True)
    doc = Document()

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        rows = list(ws.iter_rows(values_only=True))
        # Trim completely empty trailing rows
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


def _docx_to_pptx(src: Path, dest: Path) -> list[Path]:
    from docx import Document
    from pptx import Presentation

    doc = Document(src)
    prs = Presentation()
    title_content_layout = prs.slide_layouts[1]

    sections: list[tuple[str, list[str]]] = []
    current_title = src.stem
    current_bullets: list[str] = []

    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        style_name = (para.style.name or "").lower() if para.style else ""
        if style_name.startswith("heading"):
            if current_bullets or sections:
                sections.append((current_title, current_bullets))
            current_title = text
            current_bullets = []
        else:
            current_bullets.append(text)
            if len(current_bullets) >= 6:
                sections.append((current_title, current_bullets))
                current_title = f"{current_title} (cont.)"
                current_bullets = []

    if current_bullets or not sections:
        sections.append((current_title, current_bullets))

    for title, bullets in sections:
        slide = prs.slides.add_slide(title_content_layout)
        slide.shapes.title.text = title
        tf = slide.placeholders[1].text_frame
        tf.clear()
        for idx, bullet in enumerate(bullets):
            p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
            p.text = bullet

    prs.save(dest)
    return [dest]


def _pptx_to_docx(src: Path, dest: Path) -> list[Path]:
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


def _xlsx_to_pptx(src: Path, dest: Path) -> list[Path]:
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
            suffix = "" if chunk_start == 0 else f" (rows {chunk_start + 1}-{chunk_start + len(chunk)})"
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


def _pptx_to_xlsx(src: Path, dest: Path) -> list[Path]:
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


# --- Recursive / chained conversion router ---

def convert_file(
    src: Path,
    target_ext: str,
    dest: Path,
    runner: StepRunner,
    image_docx_mode: str = "ocr",
) -> list[Path]:
    """
    Route any supported source file to any supported target format, showing
    each intermediate/chained step one by one via StepRunner.
    """
    src_ext = src.suffix.lower()
    target_ext = target_ext.lower()
    src_group = _ext_group(src_ext)
    target_group = _ext_group(target_ext)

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
                lambda: _image_to_image(src, dest, target_ext),
            )

        # 2. Image -> PDF
        if src_group == "image" and target_group == "pdf":
            return runner.run(
                "Wrapping image into PDF via img2pdf",
                lambda: _image_to_pdf(src, dest, tmp_dir),
            )

        # 3. Image -> Office
        if src_group == "image" and target_group == "word":
            step_label = (
                "Embedding image into DOCX via python-docx"
                if image_docx_mode == "embed"
                else "Running Tesseract OCR and building DOCX"
            )
            return runner.run(step_label, lambda: _image_to_docx(src, dest, image_docx_mode))

        if src_group == "image" and target_group == "powerpoint":
            return runner.run(
                "Placing image onto slide via python-pptx",
                lambda: _image_to_pptx(src, dest),
            )

        if src_group == "image" and target_group == "excel":
            return runner.run(
                "Detecting table/text with img2table + Tesseract -> XLSX",
                lambda: _image_to_xlsx(src, dest),
            )

        # 4. Office -> PDF (direct via LibreOffice, handles legacy .doc/.xls/.ppt too)
        if src_group in {"word", "excel", "powerpoint"} and target_group == "pdf":
            produced = runner.run(
                f"Rendering {src_ext.upper()} to PDF via LibreOffice",
                lambda: _libreoffice_convert(src, "pdf", tmp_dir, lo_profile),
            )
            runner.run("Saving output PDF", lambda: shutil.move(str(produced), str(dest)))
            return [dest]

        # 5. Office -> Image (chained: Office -> PDF -> Image)
        if src_group in {"word", "excel", "powerpoint"} and target_group == "image":
            mid_pdf = runner.run(
                f"Rendering {src_ext.upper()} to intermediate PDF via LibreOffice",
                lambda: _libreoffice_convert(src, "pdf", tmp_dir, lo_profile),
            )
            return runner.run(
                f"Rasterizing PDF pages to {target_ext.upper()} via PyMuPDF",
                lambda: _pdf_to_images(mid_pdf, dest, target_ext),
            )

        # 6. PDF -> Image
        if src_group == "pdf" and target_group == "image":
            return runner.run(
                f"Rasterizing PDF pages to {target_ext.upper()} via PyMuPDF",
                lambda: _pdf_to_images(src, dest, target_ext),
            )

        # 7. PDF -> DOCX (chained OCR if scanned -> pdf2docx editable text + bullet cleanup)
        if src_group == "pdf" and target_group == "word":
            has_text = runner.run("Inspecting PDF text layer via PyMuPDF", lambda: _pdf_has_text(src))
            work_pdf = src
            if not has_text:
                ocr_out = tmp_dir / f"{src.stem}_ocr.pdf"
                work_pdf = runner.run(
                    "Scanned PDF detected — running OCRmyPDF + Tesseract",
                    lambda: _ocr_pdf(src, ocr_out),
                )
            runner.run(
                "Reconstructing DOCX layout via pdf2docx",
                lambda: _pdf_to_docx(work_pdf, dest),
            )
            runner.run("Cleaning up symbol bullets via python-docx", lambda: _cleanup_docx_bullets(dest))
            return [dest]

        # 8. PDF -> XLSX
        if src_group == "pdf" and target_group == "excel":
            has_text = runner.run("Inspecting PDF text layer via PyMuPDF", lambda: _pdf_has_text(src))
            label = (
                "Extracting tables via pdfplumber -> openpyxl"
                if has_text
                else "Scanned PDF detected — extracting tables via img2table + Tesseract"
            )
            return runner.run(label, lambda: _pdf_to_xlsx(src, dest, is_scanned=not has_text))

        # 9. PDF -> PPTX
        if src_group == "pdf" and target_group == "powerpoint":
            return runner.run(
                "Rendering PDF pages into PPTX slides via PyMuPDF + python-pptx",
                lambda: _pdf_to_pptx(src, dest, tmp_dir),
            )

        # 10. Office <-> Office (normalize legacy .doc/.xls/.ppt first if needed)
        work_src = src
        if src_ext == ".doc":
            work_src = runner.run(
                "Upgrading legacy .DOC to .DOCX via LibreOffice",
                lambda: _libreoffice_convert(src, "docx", tmp_dir, lo_profile),
            )
            if target_ext == ".docx":
                runner.run("Saving output DOCX", lambda: shutil.move(str(work_src), str(dest)))
                return [dest]
        elif src_ext == ".xls":
            work_src = runner.run(
                "Upgrading legacy .XLS to .XLSX via LibreOffice",
                lambda: _libreoffice_convert(src, "xlsx", tmp_dir, lo_profile),
            )
            if target_ext == ".xlsx":
                runner.run("Saving output XLSX", lambda: shutil.move(str(work_src), str(dest)))
                return [dest]
        elif src_ext == ".ppt":
            work_src = runner.run(
                "Upgrading legacy .PPT to .PPTX via LibreOffice",
                lambda: _libreoffice_convert(src, "pptx", tmp_dir, lo_profile),
            )
            if target_ext == ".pptx":
                runner.run("Saving output PPTX", lambda: shutil.move(str(work_src), str(dest)))
                return [dest]

        if src_group == "word" and target_group == "excel":
            return runner.run(
                "Extracting tables/text from DOCX -> XLSX",
                lambda: _docx_to_xlsx(work_src, dest),
            )
        if src_group == "excel" and target_group == "word":
            return runner.run(
                "Building formatted DOCX tables from XLSX",
                lambda: _xlsx_to_docx(work_src, dest),
            )
        if src_group == "word" and target_group == "powerpoint":
            return runner.run(
                "Generating PPTX slides from DOCX sections",
                lambda: _docx_to_pptx(work_src, dest),
            )
        if src_group == "powerpoint" and target_group == "word":
            return runner.run(
                "Extracting slide text/tables/notes from PPTX -> DOCX",
                lambda: _pptx_to_docx(work_src, dest),
            )
        if src_group == "excel" and target_group == "powerpoint":
            return runner.run(
                "Creating PPTX table slides from XLSX sheets",
                lambda: _xlsx_to_pptx(work_src, dest),
            )
        if src_group == "powerpoint" and target_group == "excel":
            return runner.run(
                "Extracting slide tables/text from PPTX -> XLSX",
                lambda: _pptx_to_xlsx(work_src, dest),
            )

        raise ValueError(f"Unsupported conversion route: {src_ext} -> {target_ext}")


# --- Interactive prompts ---

def _clean_path_input(raw: str) -> Path:
    cleaned = raw.strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in {"'", '"'}:
        cleaned = cleaned[1:-1]
    return Path(cleaned).expanduser().resolve()


def prompt_source_group() -> SourceGroup | None:
    print(bold("\nSelect source file type:"))
    for grp in SOURCE_GROUPS:
        print(f"  [{cyan(grp.key)}] {grp.label}")
    print(f"  [{dim('0')}] Exit")

    by_key = {g.key: g for g in SOURCE_GROUPS}
    while True:
        choice = input(bold("\nChoice: ")).strip()
        if choice in {"0", "q", "quit", "exit"}:
            return None
        if choice in by_key:
            return by_key[choice]
        print(yellow("Invalid selection. Enter 1-5, or 0 to exit."))


def prompt_source_file(group: SourceGroup) -> Path | None:
    exts_str = ", ".join(group.extensions)
    print(dim(f"\nExpected extension(s): {exts_str}  (type 'b' to go back)"))
    while True:
        raw = input(bold("Enter source file path: ")).strip()
        if raw.lower() in {"b", "back"}:
            return None
        if not raw:
            continue
        path = _clean_path_input(raw)
        if not path.exists():
            print(red(f"File not found: {path}"))
            continue
        if not path.is_file():
            print(red(f"Path is not a file: {path}"))
            continue
        if path.suffix.lower() not in group.extensions:
            print(yellow(f"Extension '{path.suffix}' does not match {group.label}."))
            continue
        return path


def prompt_target_format(src: Path) -> TargetFormat | None:
    src_ext = src.suffix.lower()
    available = [fmt for fmt in TARGET_FORMATS if fmt.ext != src_ext]

    print(bold(f"\nConvert '{src.name}' to:"))
    menu: dict[str, TargetFormat] = {}
    for idx, fmt in enumerate(available, start=1):
        key = str(idx)
        menu[key] = fmt
        print(f"  [{cyan(key)}] {fmt.label}")
    print(f"  [{dim('0')}] Back")

    while True:
        choice = input(bold("\nTarget format: ")).strip()
        if choice in {"0", "b", "back"}:
            return None
        if choice in menu:
            return menu[choice]
        print(yellow(f"Invalid selection. Enter 1-{len(available)}, or 0 to go back."))


def prompt_image_docx_mode() -> str:
    print(bold("\nHow should the image be converted to DOCX?"))
    print(f"  [{cyan('1')}] OCR text into editable paragraphs (Tesseract)")
    print(f"  [{cyan('2')}] Embed image directly onto a Word page")
    while True:
        choice = input(bold("Mode [1]: ")).strip() or "1"
        if choice == "1":
            return "ocr"
        if choice == "2":
            return "embed"
        print(yellow("Enter 1 or 2."))


def prompt_output_path(src: Path, target_ext: str) -> Path:
    default_path = _unique_path(src.with_suffix(target_ext))
    raw = input(bold(f"\nOutput path [{dim(str(default_path))}]: ")).strip()
    if not raw:
        return default_path

    chosen = _clean_path_input(raw)
    if chosen.is_dir():
        return _unique_path(chosen / f"{src.stem}{target_ext}")
    if chosen.suffix.lower() != target_ext:
        chosen = chosen.with_suffix(target_ext)
    return chosen


def main() -> int:
    print(bold(cyan("\n=== Offline Document Converter (CLI v1) ===")))
    runner = StepRunner()

    try:
        while True:
            group = prompt_source_group()
            if group is None:
                print("Goodbye.")
                return 0

            src = prompt_source_file(group)
            if src is None:
                continue

            target = prompt_target_format(src)
            if target is None:
                continue

            image_docx_mode = "ocr"
            if _ext_group(src.suffix) == "image" and target.group == "word":
                image_docx_mode = prompt_image_docx_mode()

            dest = prompt_output_path(src, target.ext)

            print(bold(f"\nConverting {src.name} -> {target.ext.upper()}"))
            try:
                outputs = convert_file(
                    src=src,
                    target_ext=target.ext,
                    dest=dest,
                    runner=runner,
                    image_docx_mode=image_docx_mode,
                )
            except Exception as exc:
                print(bold(red(f"\nConversion failed: {exc}")))
            else:
                print(bold(green("\nDone! Saved output:")))
                if len(outputs) == 1:
                    print(f"  {outputs[0]}")
                else:
                    print(f"  {outputs[0].parent}/ ({len(outputs)} files)")

            again = input(bold("\nConvert another file? [Y/n]: ")).strip().lower()
            if again in {"n", "no"}:
                print("Goodbye.")
                return 0
    except (EOFError, KeyboardInterrupt):
        print("\nExiting.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

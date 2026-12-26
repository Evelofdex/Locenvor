"""Shared low-level conversion primitives (LibreOffice, Pillow, PDF inspection, OCR)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from formats import pillow_format_name


def libreoffice_convert(src: Path, target_fmt: str, out_dir: Path, profile_dir: Path) -> Path:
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


def save_pillow_image(img, dest: Path, target_ext: str) -> None:
    from PIL import Image

    fmt = pillow_format_name(target_ext)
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


def extracted_table_rows(table) -> list[list[str]]:
    """Extract rows from an img2table ExtractedTable without requiring pandas."""
    rows: list[list[str]] = []
    for row_idx in sorted(table.content.keys()):
        cells = table.content[row_idx]
        rows.append(["" if cell.value is None else str(cell.value).strip() for cell in cells])
    return rows


def pdf_has_text(pdf_path: Path) -> bool:
    import pymupdf

    doc = pymupdf.open(pdf_path)
    try:
        for page in doc:
            if page.get_text("text").strip():
                return True
        return False
    finally:
        doc.close()


def ocr_pdf(pdf_path: Path, out_pdf: Path) -> Path:
    import ocrmypdf

    ocrmypdf.ocr(
        str(pdf_path),
        str(out_pdf),
        language="eng",
        force_ocr=True,
        progress_bar=False,
    )
    return out_pdf

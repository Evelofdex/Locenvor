"""Wrap an image losslessly into a PDF via img2pdf (with alpha flattening fallback)."""

from __future__ import annotations

from pathlib import Path

from converters.common import save_pillow_image


def convert(src: Path, dest: Path, tmp_dir: Path) -> list[Path]:
    import img2pdf
    from PIL import Image

    try:
        with dest.open("wb") as fh:
            fh.write(img2pdf.convert(str(src)))
        return [dest]
    except Exception:
        flat_path = tmp_dir / f"{src.stem}_flat.jpg"
        with Image.open(src) as img:
            save_pillow_image(img, flat_path, ".jpg")
        with dest.open("wb") as fh:
            fh.write(img2pdf.convert(str(flat_path)))
        return [dest]

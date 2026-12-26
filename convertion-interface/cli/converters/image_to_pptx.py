"""Place an image fitted onto a PowerPoint slide via Pillow + python-pptx."""

from __future__ import annotations

from pathlib import Path


def convert(src: Path, dest: Path) -> list[Path]:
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

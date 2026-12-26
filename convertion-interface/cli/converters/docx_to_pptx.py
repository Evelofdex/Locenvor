"""Generate PPTX slides from DOCX headings and paragraphs via python-docx + python-pptx."""

from __future__ import annotations

from pathlib import Path


def convert(src: Path, dest: Path) -> list[Path]:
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

#!/usr/bin/env python3
"""
Offline Document Converter - Interactive CLI (v1).

Parent CLI script launched by core.py inside .venv once dependencies are verified.
Handles interactive menus/prompts and delegates conversion execution to router.py
and the dedicated converter modules under ./converters/.
"""

from __future__ import annotations

import logging
import warnings
from pathlib import Path

# Silence noisy third-party deprecation/info logs so terminal animations stay clean
warnings.filterwarnings("ignore", category=FutureWarning)
logging.getLogger().setLevel(logging.ERROR)

from formats import SOURCE_GROUPS, TARGET_FORMATS, SourceGroup, TargetFormat, ext_group, unique_path
from router import convert_file
from ui import StepRunner, bold, cyan, dim, green, red, yellow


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
    default_path = unique_path(src.with_suffix(target_ext))
    raw = input(bold(f"\nOutput path [{dim(str(default_path))}]: ")).strip()
    if not raw:
        return default_path

    chosen = _clean_path_input(raw)
    if chosen.is_dir():
        return unique_path(chosen / f"{src.stem}{target_ext}")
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
            if ext_group(src.suffix) == "image" and target.group == "word":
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

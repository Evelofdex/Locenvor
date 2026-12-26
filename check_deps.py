#!/usr/bin/env python3
"""
Offline Document Converter - Linux Dependency Checker & Installer.

Uses only the Python standard library so it can run on a bare Linux system
before any third-party packages are installed.

All dependencies checked here are REQUIRED (one recommended, non-redundant
tool per capability, standardized on LibreOffice + PyMuPDF + Tesseract + Ghostscript).
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable


# --- Terminal formatting helpers ---

USE_COLOR = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def color(text: str, code: str) -> str:
    if not USE_COLOR:
        return text
    return f"\033[{code}m{text}\033[0m"


def green(text: str) -> str:
    return color(text, "32")


def red(text: str) -> str:
    return color(text, "31")


def cyan(text: str) -> str:
    return color(text, "36")


def bold(text: str) -> str:
    return color(text, "1")


def dim(text: str) -> str:
    return color(text, "2")


# --- Data model ---

@dataclass
class Dependency:
    name: str
    category: str
    description: str
    check_fn: Callable[[], tuple[bool, str]]
    system_pkgs: dict[str, list[str]] = field(default_factory=dict)
    pip_pkg: str | None = None


@dataclass
class CheckResult:
    dep: Dependency
    available: bool
    detail: str


# --- Environment helpers ---

PROJECT_ROOT = Path(__file__).resolve().parent
VENV_DIR = PROJECT_ROOT / ".venv"
VENV_PYTHON = VENV_DIR / "bin" / "python"

_FONT_FAMILIES_CACHE: set[str] | None = None
_VENV_MODULES_CACHE: dict[str, bool] = {}


def detect_package_manager() -> str | None:
    for mgr in ("pacman", "apt-get", "dnf", "zypper"):
        if shutil.which(mgr):
            return mgr
    return None


def get_installed_font_families() -> set[str]:
    global _FONT_FAMILIES_CACHE
    if _FONT_FAMILIES_CACHE is not None:
        return _FONT_FAMILIES_CACHE

    families: set[str] = set()
    if shutil.which("fc-list"):
        try:
            proc = subprocess.run(
                ["fc-list", ":", "family"],
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
            )
            for line in proc.stdout.splitlines():
                for part in line.split(","):
                    cleaned = part.strip().lower()
                    if cleaned:
                        families.add(cleaned)
        except OSError:
            pass
    else:
        font_dirs = [
            Path("/usr/share/fonts"),
            Path("/usr/local/share/fonts"),
            Path.home() / ".local/share/fonts",
        ]
        for font_dir in font_dirs:
            if font_dir.is_dir():
                for p in font_dir.rglob("*"):
                    if p.suffix.lower() in {".ttf", ".otf", ".ttc"}:
                        families.add(p.stem.lower())

    _FONT_FAMILIES_CACHE = families
    return families


def check_python_runtime() -> tuple[bool, str]:
    v = sys.version_info
    ver_str = f"Python {v.major}.{v.minor}.{v.micro}"
    has_venv = importlib.util.find_spec("venv") is not None
    if v < (3, 11):
        return False, f"{ver_str} (requires Python 3.11+)"
    if not has_venv and not shutil.which("uv"):
        return False, f"{ver_str} (missing 'venv' module)"
    if v >= (3, 14):
        return True, f"{ver_str} (note: 3.11-3.13 recommended for binary wheels)"
    return True, ver_str


def check_command(
    binaries: list[str],
    version_args: list[str] | None = None,
) -> Callable[[], tuple[bool, str]]:
    def _check() -> tuple[bool, str]:
        for binary in binaries:
            path = shutil.which(binary)
            if path:
                if version_args:
                    try:
                        proc = subprocess.run(
                            [path, *version_args],
                            capture_output=True,
                            text=True,
                            check=False,
                            timeout=5,
                        )
                        first_line = (proc.stdout or proc.stderr).strip().splitlines()
                        if first_line:
                            return True, f"{path} ({first_line[0][:55]})"
                    except (OSError, subprocess.TimeoutExpired):
                        pass
                return True, path
        return False, f"command not found ({' / '.join(binaries)})"

    return _check


def check_tesseract_eng() -> tuple[bool, str]:
    tess = shutil.which("tesseract")
    if not tess:
        return False, "tesseract binary not installed"
    try:
        proc = subprocess.run(
            [tess, "--list-langs"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        langs = {
            line.strip()
            for line in (proc.stdout + "\n" + proc.stderr).splitlines()
            if line.strip() and not line.lower().startswith("list of available")
        }
        if "eng" in langs:
            return True, f"eng available ({len(langs)} lang(s) total)"
        return False, "tesseract found, but 'eng' traineddata missing"
    except (OSError, subprocess.TimeoutExpired):
        return False, "failed to query tesseract languages"


def check_font(match_substring: str) -> Callable[[], tuple[bool, str]]:
    needle = match_substring.lower()

    def _check() -> tuple[bool, str]:
        families = get_installed_font_families()
        matches = sorted(f for f in families if needle in f)
        if matches:
            return True, f"matched '{matches[0]}'"
        return False, f"no font family matching '{match_substring}'"

    return _check


def _module_in_venv(module_name: str) -> bool:
    if not VENV_PYTHON.is_file():
        return False
    if module_name in _VENV_MODULES_CACHE:
        return _VENV_MODULES_CACHE[module_name]
    try:
        proc = subprocess.run(
            [
                str(VENV_PYTHON),
                "-c",
                f"import importlib.util, sys; sys.exit(0 if importlib.util.find_spec({module_name!r}) else 1)",
            ],
            capture_output=True,
            check=False,
            timeout=5,
        )
        found = proc.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        found = False
    _VENV_MODULES_CACHE[module_name] = found
    return found


def check_python_module(module_name: str) -> Callable[[], tuple[bool, str]]:
    def _check() -> tuple[bool, str]:
        if VENV_PYTHON.is_file():
            if _module_in_venv(module_name):
                return True, "installed in .venv"
            return False, f"module '{module_name}' not found in .venv"
        if importlib.util.find_spec(module_name) is not None:
            return True, "installed in current Python"
        return False, f"module '{module_name}' not found"

    return _check


# --- Required dependency registry (matches notes/requirements.md) ---

def build_dependencies() -> list[Dependency]:
    return [
        # 1. Runtime & Environment
        Dependency(
            name="Python 3.11+ & venv",
            category="Runtime & Environment",
            description="Python runtime with virtual environment support",
            check_fn=check_python_runtime,
            system_pkgs={
                "pacman": ["python"],
                "apt-get": ["python3", "python3-venv", "python3-pip"],
                "dnf": ["python3", "python3-pip"],
                "zypper": ["python3", "python3-pip"],
            },
        ),
        # 2. External Linux Programs
        Dependency(
            name="LibreOffice (soffice)",
            category="External Linux Programs",
            description="Office (DOCX/XLSX/PPTX/DOC/XLS/PPT) -> PDF & format normalization",
            check_fn=check_command(["soffice", "libreoffice"], ["--version"]),
            system_pkgs={
                "pacman": ["libreoffice-fresh"],
                "apt-get": ["libreoffice-writer", "libreoffice-calc", "libreoffice-impress"],
                "dnf": ["libreoffice-writer", "libreoffice-calc", "libreoffice-impress"],
                "zypper": ["libreoffice-writer", "libreoffice-calc", "libreoffice-impress"],
            },
        ),
        Dependency(
            name="Tesseract OCR",
            category="External Linux Programs",
            description="Offline OCR engine for scanned PDFs & images",
            check_fn=check_command(["tesseract"], ["--version"]),
            system_pkgs={
                "pacman": ["tesseract"],
                "apt-get": ["tesseract-ocr"],
                "dnf": ["tesseract"],
                "zypper": ["tesseract-ocr"],
            },
        ),
        Dependency(
            name="Tesseract English Data",
            category="External Linux Programs",
            description="English traineddata model for Tesseract OCR",
            check_fn=check_tesseract_eng,
            system_pkgs={
                "pacman": ["tesseract-data-eng"],
                "apt-get": ["tesseract-ocr-eng"],
                "dnf": ["tesseract-langpack-eng"],
                "zypper": ["tesseract-ocr-traineddata-english"],
            },
        ),
        Dependency(
            name="Ghostscript (gs)",
            category="External Linux Programs",
            description="PDF compression presets & optimization (also used by ocrmypdf)",
            check_fn=check_command(["gs"], ["--version"]),
            system_pkgs={
                "pacman": ["ghostscript"],
                "apt-get": ["ghostscript"],
                "dnf": ["ghostscript"],
                "zypper": ["ghostscript"],
            },
        ),
        # 3. Linux Metric-Compatible Fonts
        Dependency(
            name="Liberation Fonts",
            category="Linux Metric-Compatible Fonts",
            description="Metric-compatible replacements for Arial / Times / Courier",
            check_fn=check_font("liberation sans"),
            system_pkgs={
                "pacman": ["ttf-liberation"],
                "apt-get": ["fonts-liberation"],
                "dnf": ["liberation-fonts"],
                "zypper": ["liberation-fonts"],
            },
        ),
        Dependency(
            name="Carlito Font",
            category="Linux Metric-Compatible Fonts",
            description="Metric-compatible replacement for Calibri",
            check_fn=check_font("carlito"),
            system_pkgs={
                "pacman": ["ttf-carlito"],
                "apt-get": ["fonts-crosextra-carlito"],
                "dnf": ["google-crosextra-carlito-fonts"],
                "zypper": ["google-carlito-fonts"],
            },
        ),
        Dependency(
            name="Caladea Font",
            category="Linux Metric-Compatible Fonts",
            description="Metric-compatible replacement for Cambria",
            check_fn=check_font("caladea"),
            system_pkgs={
                "pacman": ["ttf-caladea"],
                "apt-get": ["fonts-crosextra-caladea"],
                "dnf": ["google-crosextra-caladea-fonts"],
                "zypper": ["google-caladea-fonts"],
            },
        ),
        Dependency(
            name="DejaVu Fonts",
            category="Linux Metric-Compatible Fonts",
            description="Broad Unicode glyph coverage",
            check_fn=check_font("dejavu sans"),
            system_pkgs={
                "pacman": ["ttf-dejavu"],
                "apt-get": ["fonts-dejavu"],
                "dnf": ["dejavu-sans-fonts"],
                "zypper": ["dejavu-fonts"],
            },
        ),
        Dependency(
            name="Noto Fonts",
            category="Linux Metric-Compatible Fonts",
            description="Fallback multilingual Unicode fonts",
            check_fn=check_font("noto sans"),
            system_pkgs={
                "pacman": ["noto-fonts"],
                "apt-get": ["fonts-noto-core"],
                "dnf": ["google-noto-sans-fonts"],
                "zypper": ["google-noto-sans-fonts"],
            },
        ),
        # 4. Python Libraries (All Required)
        Dependency(
            name="pymupdf (fitz)",
            category="Python Libraries",
            description="PDF -> Images, PDF extraction & merge/split/rotate",
            check_fn=check_python_module("fitz"),
            pip_pkg="pymupdf",
        ),
        Dependency(
            name="pillow (PIL)",
            category="Python Libraries",
            description="Image <-> Image conversion, resize & color normalization",
            check_fn=check_python_module("PIL"),
            pip_pkg="pillow",
        ),
        Dependency(
            name="img2pdf",
            category="Python Libraries",
            description="Lossless Images -> PDF wrapping without JPEG re-encoding",
            check_fn=check_python_module("img2pdf"),
            pip_pkg="img2pdf",
        ),
        Dependency(
            name="pdf2docx",
            category="Python Libraries",
            description="Digital PDF -> DOCX layout reconstruction",
            check_fn=check_python_module("pdf2docx"),
            pip_pkg="pdf2docx",
        ),
        Dependency(
            name="python-docx",
            category="Python Libraries",
            description="Read & generate .docx files",
            check_fn=check_python_module("docx"),
            pip_pkg="python-docx",
        ),
        Dependency(
            name="openpyxl",
            category="Python Libraries",
            description="Read & generate .xlsx files",
            check_fn=check_python_module("openpyxl"),
            pip_pkg="openpyxl",
        ),
        Dependency(
            name="python-pptx",
            category="Python Libraries",
            description="Read & generate .pptx files",
            check_fn=check_python_module("pptx"),
            pip_pkg="python-pptx",
        ),
        Dependency(
            name="pdfplumber",
            category="Python Libraries",
            description="Structured table extraction for digital PDF -> XLSX",
            check_fn=check_python_module("pdfplumber"),
            pip_pkg="pdfplumber",
        ),
        Dependency(
            name="pikepdf",
            category="Python Libraries",
            description="qpdf-backed PDF compression, encryption & metadata editing",
            check_fn=check_python_module("pikepdf"),
            pip_pkg="pikepdf",
        ),
        Dependency(
            name="pytesseract",
            category="Python Libraries",
            description="Python interface to Tesseract OCR (Images/PDF -> text/DOCX)",
            check_fn=check_python_module("pytesseract"),
            pip_pkg="pytesseract",
        ),
        Dependency(
            name="ocrmypdf",
            category="Python Libraries",
            description="Turns scanned image-only PDFs into searchable PDFs",
            check_fn=check_python_module("ocrmypdf"),
            pip_pkg="ocrmypdf",
        ),
        Dependency(
            name="img2table",
            category="Python Libraries",
            description="Table/grid detection in images & scanned PDFs -> XLSX",
            check_fn=check_python_module("img2table"),
            pip_pkg="img2table",
        ),
    ]


# --- Interactive live checking ---

def run_checks(deps: list[Dependency], delay: float) -> list[CheckResult]:
    results: list[CheckResult] = []
    current_category: str | None = None
    is_tty = sys.stdout.isatty()

    print(bold("\nOffline Document Converter — Dependency Check\n"))

    for dep in deps:
        if dep.category != current_category:
            current_category = dep.category
            print(bold(cyan(f"==> {current_category}")))

        checking_line = f"  [ .. ] Checking {dep.name}..."
        if is_tty:
            sys.stdout.write(checking_line)
            sys.stdout.flush()
        else:
            print(checking_line, flush=True)

        if delay > 0:
            time.sleep(delay)

        available, detail = dep.check_fn()
        results.append(CheckResult(dep=dep, available=available, detail=detail))

        badge = green("[ OK ]") if available else red("[MISS]")
        final_line = f"  {badge} {dep.name:<28} {dim(detail)}"
        if is_tty:
            sys.stdout.write(f"\r\033[K{final_line}\n")
        else:
            print(final_line)
        sys.stdout.flush()

    return results


# --- Build & execute installation plan ---

def build_install_commands(
    missing: list[CheckResult],
    all_results: list[CheckResult],
    pkg_mgr: str | None,
) -> tuple[list[str], list[str], list[list[str]]]:
    """Return (system_packages, python_packages, shell_commands)."""
    sys_pkgs: list[str] = []
    py_pkgs: list[str] = []

    for item in missing:
        if item.dep.system_pkgs and pkg_mgr and pkg_mgr in item.dep.system_pkgs:
            for pkg in item.dep.system_pkgs[pkg_mgr]:
                if pkg not in sys_pkgs:
                    sys_pkgs.append(pkg)
        if item.dep.pip_pkg and item.dep.pip_pkg not in py_pkgs:
            py_pkgs.append(item.dep.pip_pkg)

    # When creating a brand-new isolated .venv, include all required Python deps
    # so .venv is self-contained even if some existed only in system Python.
    if py_pkgs and not VENV_PYTHON.is_file():
        for item in all_results:
            if item.dep.pip_pkg and item.dep.pip_pkg not in py_pkgs:
                py_pkgs.append(item.dep.pip_pkg)

    commands: list[list[str]] = []

    if sys_pkgs and pkg_mgr:
        if pkg_mgr == "pacman":
            commands.append(["sudo", "pacman", "-S", "--needed", *sys_pkgs])
        elif pkg_mgr == "apt-get":
            commands.append(["sudo", "apt-get", "update"])
            commands.append(["sudo", "apt-get", "install", "-y", *sys_pkgs])
        elif pkg_mgr == "dnf":
            commands.append(["sudo", "dnf", "install", "-y", *sys_pkgs])
        elif pkg_mgr == "zypper":
            commands.append(["sudo", "zypper", "install", "-y", *sys_pkgs])

    if py_pkgs:
        uv_bin = shutil.which("uv")
        if uv_bin:
            if not VENV_PYTHON.is_file():
                commands.append([uv_bin, "venv", str(VENV_DIR)])
            commands.append(
                [uv_bin, "pip", "install", "--python", str(VENV_PYTHON), *py_pkgs]
            )
        else:
            if not VENV_PYTHON.is_file():
                commands.append([sys.executable, "-m", "venv", str(VENV_DIR)])
            commands.append([str(VENV_PYTHON), "-m", "pip", "install", *py_pkgs])

    return sys_pkgs, py_pkgs, commands


def print_summary_and_prompt(
    results: list[CheckResult],
    check_only: bool,
) -> int:
    missing = [r for r in results if not r.available]
    installed_count = len(results) - len(missing)

    print("\n" + "=" * 68)
    print(bold("SUMMARY"))
    print("=" * 68)
    print(f"  Installed : {green(str(installed_count))} / {len(results)}")
    print(f"  Missing   : {red(str(len(missing))) if missing else green('0')}")

    if not missing:
        print(bold(green("\nRESULT: Everything is installed and ready to go!")))
        return 0

    print(bold(red("\nNot Yet Installed:")))
    for r in missing:
        print(f"  - {r.dep.name}: {dim(r.dep.description)}")

    print(bold(red("\nRESULT: NOT everything is installed yet.")))

    pkg_mgr = detect_package_manager()
    sys_pkgs, py_pkgs, commands = build_install_commands(missing, results, pkg_mgr)

    print(bold("\nPackages Needed to Install:"))
    sys_label = f"System ({pkg_mgr or 'unknown'})"
    py_label = "Python (.venv)" if VENV_PYTHON.is_file() else "Python (new .venv)"
    if sys_pkgs:
        print(f"  {sys_label:<20}: {', '.join(sys_pkgs)}")
    elif any(r.dep.system_pkgs for r in missing) and not pkg_mgr:
        print(red("  System              : No supported Linux package manager (pacman/apt-get/dnf/zypper) detected."))
    if py_pkgs:
        print(f"  {py_label:<20}: {', '.join(py_pkgs)}")

    if not commands:
        return 1

    print(bold("\nCommands to run:"))
    for cmd in commands:
        print(f"  $ {' '.join(cmd)}")

    if check_only:
        return 1

    print()
    try:
        answer = input(bold("Install the missing packages now? [y/N]: ")).strip().lower()
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled.")
        return 1

    if answer not in {"y", "yes"}:
        print("Installation skipped.")
        return 1

    print()
    for cmd in commands:
        print(bold(cyan(f">>> Running: {' '.join(cmd)}")))
        proc = subprocess.run(cmd, check=False)
        if proc.returncode != 0:
            print(bold(red(f"\nCommand failed with exit code {proc.returncode}.")))
            return proc.returncode

    print(bold(green("\nInstallation complete! Re-run check_deps.py to verify everything is OK.")))
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check and optionally install required dependencies for Offline Document Converter."
    )
    parser.add_argument(
        "--fast",
        action="store_true",
        help="Disable the short delay between dependency checks.",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Only check and display missing packages without prompting to install.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    deps = build_dependencies()
    results = run_checks(deps, delay=0.0 if args.fast else 0.15)
    return print_summary_and_prompt(results=results, check_only=args.check_only)


if __name__ == "__main__":
    raise SystemExit(main())

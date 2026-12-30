#!/usr/bin/env python3
"""
Offline Document Converter - Linux Dependency Checker & Installer.

Uses only the Python standard library so it can run on a bare Linux system
before any third-party packages are installed.

State persistence:
- Checks ./config/core_state.json on every run.
- If missing: assumes first-time install (no dependencies fulfilled yet), runs a full
  checkup, and writes state into ./config/core_state.json.
- If present: continues checking as usual, updates newly installed packages, and sets
  first_setup_fulfilled = True once both first_time_install and package_fulfilled are True.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable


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


def yellow(text: str) -> str:
    return color(text, "33")


def cyan(text: str) -> str:
    return color(text, "36")


def bold(text: str) -> str:
    return color(text, "1")


def dim(text: str) -> str:
    return color(text, "2")


# --- Data model ---

@dataclass
class Dependency:
    dep_id: str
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


# --- Paths & caches ---

PROJECT_ROOT = Path(__file__).resolve().parent
CONFIG_DIR = PROJECT_ROOT / "config"
STATE_FILE = CONFIG_DIR / "core_state.json"
LOGS_DIR = PROJECT_ROOT / "logs"
DEPS_LOG_FILE = LOGS_DIR / "dependecies_logs.txt"
VENV_DIR = PROJECT_ROOT / ".venv"
VENV_PYTHON = VENV_DIR / "bin" / "python"

_FONT_FAMILIES_CACHE: set[str] | None = None
_VENV_MODULES_CACHE: dict[str, bool] = {}


def reset_check_caches() -> None:
    global _FONT_FAMILIES_CACHE
    _FONT_FAMILIES_CACHE = None
    _VENV_MODULES_CACHE.clear()


# --- Environment helpers ---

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
                f"import importlib.util, sys\n"
                f"try:\n"
                f"    found = importlib.util.find_spec({module_name!r}) is not None\n"
                f"except ModuleNotFoundError:\n"
                f"    found = False\n"
                f"sys.exit(0 if found else 1)",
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
        try:
            found = importlib.util.find_spec(module_name) is not None
        except (ModuleNotFoundError, ValueError):
            found = False
        if found:
            return True, "installed in current Python"
        return False, f"module '{module_name}' not found"

    return _check


# --- State file helpers (./config/core_state.json) ---

def make_initial_state(deps: list[Dependency]) -> dict[str, Any]:
    """Default state assuming first-time install with no dependencies fulfilled yet."""
    return {
        "last_checked": None,
        "first_time_install": True,
        "package_fulfilled": False,
        "first_setup_fulfilled": False,
        "package_manager": detect_package_manager(),
        "venv_path": str(VENV_DIR),
        "summary": {
            "total": len(deps),
            "installed": 0,
            "missing": len(deps),
        },
        "installed": [],
        "missing": [d.dep_id for d in deps],
        "dependencies": {
            d.dep_id: {
                "name": d.name,
                "category": d.category,
                "installed": False,
                "detail": "not checked yet",
                "system_pkgs": d.system_pkgs,
                "pip_pkg": d.pip_pkg,
            }
            for d in deps
        },
    }


def load_previous_state(deps: list[Dependency]) -> tuple[bool, dict[str, Any]]:
    """
    Check if ./config/core_state.json exists.
    Returns (existed_and_valid, state_dict).
    """
    if not STATE_FILE.is_file():
        return False, make_initial_state(deps)

    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("dependencies"), dict):
            return True, data
    except (OSError, json.JSONDecodeError):
        pass

    return False, make_initial_state(deps)


def save_state(
    results: list[CheckResult],
    pkg_mgr: str | None,
    prev_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Write the latest check results to ./config/core_state.json."""
    installed_ids = [r.dep.dep_id for r in results if r.available]
    missing_ids = [r.dep.dep_id for r in results if not r.available]
    package_fulfilled = len(missing_ids) == 0

    first_time_install = bool(
        prev_state.get("first_time_install", True) if prev_state else True
    )
    prev_first_setup = bool(
        prev_state.get("first_setup_fulfilled", False) if prev_state else False
    )
    first_setup_fulfilled = prev_first_setup or (
        first_time_install and package_fulfilled
    )

    state: dict[str, Any] = {
        "last_checked": datetime.now().astimezone().isoformat(timespec="seconds"),
        "first_time_install": first_time_install,
        "package_fulfilled": package_fulfilled,
        "first_setup_fulfilled": first_setup_fulfilled,
        "package_manager": pkg_mgr,
        "venv_path": str(VENV_DIR),
        "summary": {
            "total": len(results),
            "installed": len(installed_ids),
            "missing": len(missing_ids),
        },
        "installed": installed_ids,
        "missing": missing_ids,
        "dependencies": {
            r.dep.dep_id: {
                "name": r.dep.name,
                "category": r.dep.category,
                "installed": r.available,
                "detail": r.detail,
                "system_pkgs": r.dep.system_pkgs,
                "pip_pkg": r.dep.pip_pkg,
            }
            for r in results
        },
    }

    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    return state


def diff_installed_changes(
    prev_state: dict[str, Any],
    results: list[CheckResult],
) -> tuple[list[str], list[str]]:
    """Return (newly_installed_names, newly_missing_names) compared to prev_state."""
    prev_deps = prev_state.get("dependencies", {})
    newly_installed: list[str] = []
    newly_missing: list[str] = []

    for r in results:
        was_installed = bool(prev_deps.get(r.dep.dep_id, {}).get("installed", False))
        if r.available and not was_installed:
            newly_installed.append(r.dep.name)
        elif not r.available and was_installed:
            newly_missing.append(r.dep.name)

    return newly_installed, newly_missing


def log_dependency_changes(
    source: str,
    newly_installed: list[str],
    newly_missing: list[str],
) -> None:
    """Append dependency additions/removals to ./logs/dependecies_logs.txt."""
    if not newly_installed and not newly_missing:
        return

    now = datetime.now()
    months = (
        "",
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    )
    date_tag = f"{now.year}:{months[now.month]}:{now.day:02d}"
    sections: list[str] = []

    if newly_installed:
        lines = ["Newly Installed last check:"]
        lines.extend(f"  + {name}" for name in newly_installed)
        sections.append("\n".join(lines))

    if newly_missing:
        lines = ["No Longer Available last check:"]
        lines.extend(f"  - {name}" for name in newly_missing)
        sections.append("\n".join(lines))

    entry = f"[{date_tag}] - {source}\n" + "\n\n".join(sections) + "\n\n"

    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    with DEPS_LOG_FILE.open("a", encoding="utf-8") as fh:
        fh.write(entry)


# --- Required dependency registry (matches notes/requirements.md) ---

def build_dependencies() -> list[Dependency]:
    return [
        # 1. Runtime & Environment
        Dependency(
            dep_id="python_runtime",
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
            dep_id="libreoffice",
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
            dep_id="tesseract",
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
            dep_id="tesseract_eng",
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
            dep_id="ghostscript",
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
            dep_id="font_liberation",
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
            dep_id="font_carlito",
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
            dep_id="font_caladea",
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
            dep_id="font_dejavu",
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
            dep_id="font_noto",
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
        Dependency(
            dep_id="font_noto_cjk",
            name="Noto CJK Fonts",
            category="Linux Metric-Compatible Fonts",
            description="Offline CJK (Japanese/Chinese/Korean) Unicode glyph coverage",
            check_fn=check_font("noto sans cjk"),
            system_pkgs={
                "pacman": ["noto-fonts-cjk"],
                "apt-get": ["fonts-noto-cjk"],
                "dnf": ["google-noto-sans-cjk-ttc-fonts"],
                "zypper": ["google-noto-sans-cjk-fonts"],
            },
        ),
        Dependency(
            dep_id="font_noto_emoji",
            name="Noto Color Emoji",
            category="Linux Metric-Compatible Fonts",
            description="Offline color emoji glyph coverage for spreadsheets & docs",
            check_fn=check_font("noto color emoji"),
            system_pkgs={
                "pacman": ["noto-fonts-emoji"],
                "apt-get": ["fonts-noto-color-emoji"],
                "dnf": ["google-noto-emoji-color-fonts"],
                "zypper": ["google-noto-coloremoji-fonts"],
            },
        ),
        # 4. Python Libraries (All Required)
        Dependency(
            dep_id="pymupdf",
            name="pymupdf (fitz)",
            category="Python Libraries",
            description="PDF -> Images, PDF extraction & merge/split/rotate",
            check_fn=check_python_module("fitz"),
            pip_pkg="pymupdf",
        ),
        Dependency(
            dep_id="pillow",
            name="pillow (PIL)",
            category="Python Libraries",
            description="Image <-> Image conversion, resize & color normalization",
            check_fn=check_python_module("PIL"),
            pip_pkg="pillow",
        ),
        Dependency(
            dep_id="img2pdf",
            name="img2pdf",
            category="Python Libraries",
            description="Lossless Images -> PDF wrapping without JPEG re-encoding",
            check_fn=check_python_module("img2pdf"),
            pip_pkg="img2pdf",
        ),
        Dependency(
            dep_id="pdf2docx",
            name="pdf2docx",
            category="Python Libraries",
            description="Digital PDF -> DOCX layout reconstruction",
            check_fn=check_python_module("pdf2docx"),
            pip_pkg="pdf2docx",
        ),
        Dependency(
            dep_id="python_docx",
            name="python-docx",
            category="Python Libraries",
            description="Read & generate .docx files",
            check_fn=check_python_module("docx"),
            pip_pkg="python-docx",
        ),
        Dependency(
            dep_id="openpyxl",
            name="openpyxl",
            category="Python Libraries",
            description="Read & generate .xlsx files",
            check_fn=check_python_module("openpyxl"),
            pip_pkg="openpyxl",
        ),
        Dependency(
            dep_id="python_pptx",
            name="python-pptx",
            category="Python Libraries",
            description="Read & generate .pptx files",
            check_fn=check_python_module("pptx"),
            pip_pkg="python-pptx",
        ),
        Dependency(
            dep_id="pdfplumber",
            name="pdfplumber",
            category="Python Libraries",
            description="Structured table extraction for digital PDF -> XLSX",
            check_fn=check_python_module("pdfplumber"),
            pip_pkg="pdfplumber",
        ),
        Dependency(
            dep_id="pikepdf",
            name="pikepdf",
            category="Python Libraries",
            description="qpdf-backed PDF compression, encryption & metadata editing",
            check_fn=check_python_module("pikepdf"),
            pip_pkg="pikepdf",
        ),
        Dependency(
            dep_id="pytesseract",
            name="pytesseract",
            category="Python Libraries",
            description="Python interface to Tesseract OCR (Images/PDF -> text/DOCX)",
            check_fn=check_python_module("pytesseract"),
            pip_pkg="pytesseract",
        ),
        Dependency(
            dep_id="ocrmypdf",
            name="ocrmypdf",
            category="Python Libraries",
            description="Turns scanned image-only PDFs into searchable PDFs",
            check_fn=check_python_module("ocrmypdf"),
            pip_pkg="ocrmypdf",
        ),
        Dependency(
            dep_id="img2table",
            name="img2table",
            category="Python Libraries",
            description="Table/grid detection in images & scanned PDFs -> XLSX",
            check_fn=check_python_module("img2table"),
            pip_pkg="img2table",
        ),
        Dependency(
            dep_id="rapidocr_onnxruntime",
            name="rapidocr-onnxruntime",
            category="Python Libraries",
            description="Offline ONNX OCR engine (bundled models) for inverted headers, watermarks & symbols",
            check_fn=check_python_module("rapidocr_onnxruntime"),
            pip_pkg="rapidocr-onnxruntime",
        ),
        Dependency(
            dep_id="pymupdf_layout",
            name="pymupdf-layout",
            category="Python Libraries",
            description="Offline ONNX document layout & table grid ML models for PDF -> DOCX",
            check_fn=check_python_module("pymupdf.layout"),
            pip_pkg="pymupdf-layout",
        ),
        Dependency(
            dep_id="pymupdf4llm",
            name="pymupdf4llm",
            category="Python Libraries",
            description="Structured layout JSON bridge for PyMuPDF + ONNX ML pipeline",
            check_fn=check_python_module("pymupdf4llm"),
            pip_pkg="pymupdf4llm",
        ),
        Dependency(
            dep_id="flask",
            name="flask",
            category="Python Libraries",
            description="Local web server for browser-based UI (localhost:3000)",
            check_fn=check_python_module("flask"),
            pip_pkg="flask",
        ),
    ]


# --- Interactive live checking ---

def run_checks(deps: list[Dependency], delay: float) -> list[CheckResult]:
    reset_check_caches()
    results: list[CheckResult] = []
    current_category: str | None = None
    is_tty = sys.stdout.isatty()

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

def _preferred_venv_python() -> str | None:
    """Prefer Python 3.11-3.13 when creating a new .venv on Python 3.14+ hosts."""
    if sys.version_info < (3, 14):
        return sys.executable
    for name in ("python3.13", "python3.12", "python3.11"):
        found = shutil.which(name)
        if found:
            return found
    return None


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
        venv_py = _preferred_venv_python() if not VENV_PYTHON.is_file() else None
        if uv_bin:
            if not VENV_PYTHON.is_file():
                commands.append([uv_bin, "venv", "--python", venv_py or "3.12", str(VENV_DIR)])
            commands.append(
                [uv_bin, "pip", "install", "--python", str(VENV_PYTHON), *py_pkgs]
            )
        else:
            if not VENV_PYTHON.is_file():
                commands.append([venv_py or sys.executable, "-m", "venv", str(VENV_DIR)])
            commands.append([str(VENV_PYTHON), "-m", "pip", "install", *py_pkgs])

    return sys_pkgs, py_pkgs, commands


def execute_install_prompt(
    missing: list[CheckResult],
    all_results: list[CheckResult],
    pkg_mgr: str | None,
    deps: list[Dependency],
    current_state: dict[str, Any],
    delay: float = 0.15,
) -> tuple[int, dict[str, Any]]:
    """Display missing packages/commands, prompt user, install, re-check, and persist state."""
    sys_pkgs, py_pkgs, commands = build_install_commands(missing, all_results, pkg_mgr)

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
        return 1, current_state

    print(bold("\nCommands to run:"))
    for cmd in commands:
        print(f"  $ {' '.join(cmd)}")

    print()
    try:
        answer = input(bold("Install the missing packages now? [y/N]: ")).strip().lower()
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled.")
        return 1, current_state

    if answer not in {"y", "yes"}:
        print("Installation skipped.")
        return 1, current_state

    print()
    for cmd in commands:
        print(bold(cyan(f">>> Running: {' '.join(cmd)}")))
        proc = subprocess.run(cmd, check=False)
        if proc.returncode != 0:
            print(bold(red(f"\nCommand failed with exit code {proc.returncode}.")))
            # Re-check and update state for any packages that DID install before failing
            print(bold("\nRe-checking installed dependencies to update state file...\n"))
            post_results = run_checks(deps, delay=0.0)
            post_installed, post_missing = diff_installed_changes(current_state, post_results)
            log_dependency_changes("check_deps.py", post_installed, post_missing)
            post_state = save_state(post_results, pkg_mgr, prev_state=current_state)
            return proc.returncode, post_state

    print(bold("\nRe-checking dependencies after installation...\n"))
    post_results = run_checks(deps, delay=delay)
    post_installed, post_missing = diff_installed_changes(current_state, post_results)
    log_dependency_changes("check_deps.py", post_installed, post_missing)
    post_state = save_state(post_results, pkg_mgr, prev_state=current_state)

    if post_state["package_fulfilled"]:
        return 0, post_state

    still_missing = [r.dep.name for r in post_results if not r.available]
    for name in still_missing:
        print(f"  - {name}")
    return 1, post_state


def print_summary_and_prompt(
    deps: list[Dependency],
    results: list[CheckResult],
    state_existed: bool,
    prev_state: dict[str, Any],
    delay: float,
) -> int:
    pkg_mgr = detect_package_manager()
    newly_installed, newly_missing = diff_installed_changes(prev_state, results)
    current_state = save_state(results, pkg_mgr, prev_state=prev_state)

    missing = [r for r in results if not r.available]

    if state_existed:
        log_dependency_changes("check_deps.py", newly_installed, newly_missing)

    if not missing:
        print(bold(green("\nRESULT: All dependencies are fulfilled")))
        return 0

    print(bold(red("\nRESULT: NOT all dependencies are fulfilled yet.")))
    exit_code, _ = execute_install_prompt(
        missing=missing,
        all_results=results,
        pkg_mgr=pkg_mgr,
        deps=deps,
        current_state=current_state,
        delay=delay,
    )
    return exit_code


def run_interactive_setup(delay: float = 0.15) -> tuple[int, dict[str, Any]]:
    """Run the full interactive dependency check/setup and return (exit_code, latest_state)."""
    deps = build_dependencies()

    print(bold("\nOffline Document Converter — Dependency Check"))
    state_existed, prev_state = load_previous_state(deps)

    results = run_checks(deps, delay=delay)
    exit_code = print_summary_and_prompt(
        deps=deps,
        results=results,
        state_existed=state_existed,
        prev_state=prev_state,
        delay=delay,
    )
    _, latest_state = load_previous_state(deps)
    return exit_code, latest_state


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Dependency check script for Offline Document Converter."
    )
    return parser.parse_args()


def main() -> int:
    parse_args()
    exit_code, _ = run_interactive_setup()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())

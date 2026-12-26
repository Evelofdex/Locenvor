#!/usr/bin/env python3
"""
Fast, silent dependency verifier used by core.py after first-time setup is fulfilled.

Behavior:
- Produces NO terminal output when all required dependencies are present, and returns
  the verified dependency state dict directly to core.py.
- If any dependency is missing (e.g., after a silent uninstall), prints a warning
  listing the missing dependencies, updates ./config/core_state.json, and stops
  core.py from running further via SystemExit(1).
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import check_deps

PYTHON_MODULES = (
    "fitz",
    "PIL",
    "img2pdf",
    "pdf2docx",
    "docx",
    "openpyxl",
    "pptx",
    "pdfplumber",
    "pikepdf",
    "pytesseract",
    "ocrmypdf",
    "img2table",
)


def _prewarm_venv_modules() -> None:
    """Batch-check all Python modules in one call (or 0 calls if already inside .venv)."""
    if not check_deps.VENV_PYTHON.is_file():
        return

    try:
        same_python = Path(sys.executable).resolve() == check_deps.VENV_PYTHON.resolve()
    except OSError:
        same_python = False

    if same_python:
        for mod in PYTHON_MODULES:
            check_deps._VENV_MODULES_CACHE[mod] = importlib.util.find_spec(mod) is not None
        return

    probe_code = (
        "import importlib.util, json, sys; "
        "mods = sys.argv[1:]; "
        "print(json.dumps({m: importlib.util.find_spec(m) is not None for m in mods}))"
    )
    try:
        proc = subprocess.run(
            [str(check_deps.VENV_PYTHON), "-c", probe_code, *PYTHON_MODULES],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            data = json.loads(proc.stdout.strip())
            if isinstance(data, dict):
                for mod, found in data.items():
                    check_deps._VENV_MODULES_CACHE[mod] = bool(found)
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        pass


def run_fast_check(update_state: bool = True) -> dict[str, Any]:
    """
    Silently verify all required dependencies and return the result dict.
    Does not print anything to the terminal.
    """
    check_deps.reset_check_caches()
    _prewarm_venv_modules()

    deps = check_deps.build_dependencies()
    state_existed, prev_state = check_deps.load_previous_state(deps)

    results: list[check_deps.CheckResult] = []
    for dep in deps:
        available, detail = dep.check_fn()
        results.append(check_deps.CheckResult(dep=dep, available=available, detail=detail))

    if state_existed:
        newly_installed, newly_missing = check_deps.diff_installed_changes(prev_state, results)
        check_deps.log_dependency_changes("fast_checkDeps.py", newly_installed, newly_missing)

    pkg_mgr = check_deps.detect_package_manager()
    if update_state:
        state = check_deps.save_state(results, pkg_mgr, prev_state=prev_state)
    else:
        missing_ids = [r.dep.dep_id for r in results if not r.available]
        installed_ids = [r.dep.dep_id for r in results if r.available]
        state = {
            **prev_state,
            "package_fulfilled": len(missing_ids) == 0,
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

    return state


def verify_or_stop() -> dict[str, Any]:
    """
    Guard called by core.py on normal runs.
    - All dependencies fulfilled: returns state silently to core.py.
    - Missing dependencies found: prints a warning + missing list and halts core.py.
    """
    state = run_fast_check(update_state=True)
    if state.get("package_fulfilled", False):
        return state

    missing_ids: list[str] = state.get("missing", [])
    deps_map: dict[str, Any] = state.get("dependencies", {})

    print(
        check_deps.bold(
            check_deps.yellow(
                f"\nWARNING: {len(missing_ids)} required dependency(ies) missing! Stopping core."
            )
        ),
        file=sys.stderr,
    )
    for dep_id in missing_ids:
        info = deps_map.get(dep_id, {})
        name = info.get("name", dep_id)
        detail = info.get("detail", "missing")
        print(f"  - {name} ({detail})", file=sys.stderr)

    print(
        check_deps.dim("\nRun 'python3 check_deps.py' to reinstall the missing dependencies."),
        file=sys.stderr,
    )
    raise SystemExit(1)


if __name__ == "__main__":
    verify_or_stop()

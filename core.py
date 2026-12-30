#!/usr/bin/env python3
"""
Offline Document Converter - Core Entry Point.

Startup flow:
1. Check ./config/core_state.json.
2. If absent OR first_setup_fulfilled is False:
   - Run interactive check_deps.py setup and persist state to ./config/core_state.json.
   - Only mark first_setup_fulfilled = True when both first_time_install and
     package_fulfilled are True.
   - Stop if dependencies are still not fulfilled.
3. If first_setup_fulfilled is True:
   - Run fast_checkDeps.verify_or_stop() silently.
   - If all packages are fulfilled, receive state and start the app normally.
   - If any package is missing, fast_checkDeps prints a warning, lists the missing
     dependencies, and stops core.py from running further.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import check_deps
import fast_checkDeps

PROJECT_ROOT = Path(__file__).resolve().parent
CORE_STATE_FILE = PROJECT_ROOT / "config" / "core_state.json"
CLI_SCRIPT = PROJECT_ROOT / "convertion-interface" / "cli" / "cli_method.py"
WEB_SCRIPT = PROJECT_ROOT / "convertion-interface" / "local-website" / "app.py"
VENV_PYTHON = PROJECT_ROOT / ".venv" / "bin" / "python"


def load_core_state() -> dict[str, Any] | None:
    if not CORE_STATE_FILE.is_file():
        return None
    try:
        data = json.loads(CORE_STATE_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return None


def needs_first_setup(state: dict[str, Any] | None) -> bool:
    if state is None:
        return True
    return not bool(state.get("first_setup_fulfilled", False))


def run_app(deps_state: dict[str, Any] | None, cli_args: list[str] | None = None) -> int:
    """Launch cli_method.py inside .venv once dependencies are verified."""
    if not CLI_SCRIPT.is_file():
        print(f"Error: {CLI_SCRIPT.name} not found.", file=sys.stderr)
        return 1

    python_bin = str(VENV_PYTHON) if VENV_PYTHON.is_file() else sys.executable
    proc = subprocess.run([python_bin, str(CLI_SCRIPT), *(cli_args or [])], check=False)
    return proc.returncode


def run_web_app(deps_state: dict[str, Any] | None) -> int:
    """Launch the local Flask web UI (localhost:3000) inside .venv."""
    if not WEB_SCRIPT.is_file():
        print(f"Error: {WEB_SCRIPT} not found.", file=sys.stderr)
        return 1

    python_bin = str(VENV_PYTHON) if VENV_PYTHON.is_file() else sys.executable
    proc = subprocess.run([python_bin, str(WEB_SCRIPT)], check=False)
    return proc.returncode


def prompt_interface_mode() -> str | None:
    """Prompt the user to choose between terminal CLI and local browser UI."""
    print(check_deps.bold("\nSelect interface mode:"))
    print(f"  [{check_deps.cyan('1')}] CLI (Terminal)")
    print(f"  [{check_deps.cyan('2')}] Browser (Local Web UI - http://localhost:3000)")
    print(f"  [{check_deps.dim('0')}] Exit")

    try:
        while True:
            choice = input(check_deps.bold("\nMode [1/2]: ")).strip().lower()
            if choice in {"0", "q", "quit", "exit"}:
                return None
            if choice in {"1", "cli"}:
                return "cli"
            if choice in {"2", "web", "browser"}:
                return "web"
            print(check_deps.yellow("Invalid selection. Enter 1, 2, or 0 to exit."))
    except (EOFError, KeyboardInterrupt):
        print()
        return None


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "-h" in args or "--help" in args:
        return run_app(None, args)

    state = load_core_state()

    if needs_first_setup(state):
        _, latest_state = check_deps.run_interactive_setup()
        if not latest_state.get("first_setup_fulfilled", False):
            print("\nSetup incomplete. Core stopped.", file=sys.stderr)
            return 1
        deps_state = latest_state
    else:
        # Silent fast check: returns deps_state if OK, or warns and exits core.py if missing
        deps_state = fast_checkDeps.verify_or_stop()

    if args == ["--web"]:
        return run_web_app(deps_state)
    if args == ["--cli"]:
        return run_app(deps_state, [])
    if args:
        return run_app(deps_state, args)

    mode = prompt_interface_mode()
    if mode is None:
        print("Goodbye.")
        return 0
    if mode == "web":
        return run_web_app(deps_state)
    return run_app(deps_state, [])


if __name__ == "__main__":
    raise SystemExit(main())

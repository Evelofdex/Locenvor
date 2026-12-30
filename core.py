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
   - Route by flags:
     - No flags: launch Local Web UI detached (http://localhost:3000)
     - --cli: launch interactive terminal CLI
     - --menu: prompt between CLI and Browser UI
     - --web: run Local Web UI in foreground (terminal logs)
     - --uninstall: uninstall Locenvor cleanly
     - Other flags (e.g. -i ... -t ...): one-liner CLI mode
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

import check_deps
import fast_checkDeps

PROJECT_ROOT = Path(__file__).resolve().parent
CORE_STATE_FILE = PROJECT_ROOT / "config" / "core_state.json"
CLI_SCRIPT = PROJECT_ROOT / "convertion-interface" / "cli" / "cli_method.py"
WEB_SCRIPT = PROJECT_ROOT / "convertion-interface" / "local-website" / "app.py"
VENV_PYTHON = PROJECT_ROOT / ".venv" / "bin" / "python"

WEB_HOST = "127.0.0.1"
WEB_PORT = 3000
WEB_URL = f"http://localhost:{WEB_PORT}"
WEB_HEALTH_URL = f"http://{WEB_HOST}:{WEB_PORT}/api/health"
WEB_LOG_FILE = PROJECT_ROOT / "logs" / "web_server.log"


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


def _is_web_server_running(timeout: float = 0.25) -> bool:
    """Return True if Locenvor's local web server is responding on /api/health."""
    try:
        with urllib.request.urlopen(WEB_HEALTH_URL, timeout=timeout) as resp:
            if resp.status != 200:
                return False
            data = json.loads(resp.read().decode("utf-8"))
            return isinstance(data, dict) and data.get("status") == "ok"
    except (OSError, urllib.error.URLError, json.JSONDecodeError, ValueError):
        return False


def _open_browser_detached(url: str) -> None:
    """Open URL in the default browser detached from the terminal."""
    try:
        xdg_open = shutil.which("xdg-open")
        if xdg_open:
            subprocess.Popen(
                [xdg_open, url],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        else:
            webbrowser.open(url)
    except Exception:
        pass


def run_web_app(deps_state: dict[str, Any] | None, detached: bool = False) -> int:
    """Launch the local Flask web UI (localhost:3000) inside .venv."""
    if not WEB_SCRIPT.is_file():
        print(f"Error: {WEB_SCRIPT} not found.", file=sys.stderr)
        return 1

    python_bin = str(VENV_PYTHON) if VENV_PYTHON.is_file() else sys.executable

    if not detached:
        proc = subprocess.run([python_bin, str(WEB_SCRIPT)], check=False)
        return proc.returncode

    if _is_web_server_running():
        _open_browser_detached(WEB_URL)
        print(f"Locenvor is already running at {WEB_URL} (opened in browser).")
        return 0

    WEB_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with WEB_LOG_FILE.open("a", encoding="utf-8") as log_fh:
        proc = subprocess.Popen(
            [python_bin, str(WEB_SCRIPT)],
            cwd=str(PROJECT_ROOT),
            stdin=subprocess.DEVNULL,
            stdout=log_fh,
            stderr=log_fh,
            start_new_session=True,
        )

    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        rc = proc.poll()
        if rc is not None:
            print(
                f"Error: Locenvor web server exited early (code {rc}). Check logs: {WEB_LOG_FILE}",
                file=sys.stderr,
            )
            return 1
        if _is_web_server_running(timeout=0.2):
            print(f"Locenvor started in background at {WEB_URL}")
            return 0
        time.sleep(0.1)

    print(f"Locenvor launching in background at {WEB_URL} (logs: {WEB_LOG_FILE})")
    return 0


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


def _stop_running_web_server() -> None:
    """Best-effort shutdown of a running local web server before uninstalling."""
    if not _is_web_server_running(timeout=0.25):
        return
    try:
        req = urllib.request.Request(
            f"http://{WEB_HOST}:{WEB_PORT}/api/shutdown",
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=0.3):
            pass
    except (OSError, urllib.error.URLError, ValueError):
        pass


def run_uninstall(uninstall_args: list[str]) -> int:
    """Uninstall Locenvor without requiring .venv or third-party dependencies."""
    install_script = PROJECT_ROOT / "install.py"
    if not install_script.is_file():
        print(f"Error: {install_script} not found.", file=sys.stderr)
        return 1

    _stop_running_web_server()
    import install

    return install.main(["--uninstall", *uninstall_args])


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "-h" in args or "--help" in args:
        return run_app(None, args)
    if args and args[0] == "--uninstall":
        return run_uninstall(args[1:])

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

    if not args:
        return run_web_app(deps_state, detached=True)
    if args == ["--cli"]:
        return run_app(deps_state, [])
    if args == ["--web"]:
        return run_web_app(deps_state, detached=False)
    if args == ["--menu"]:
        mode = prompt_interface_mode()
        if mode is None:
            print("Goodbye.")
            return 0
        if mode == "web":
            return run_web_app(deps_state, detached=True)
        return run_app(deps_state, [])
    return run_app(deps_state, args)


if __name__ == "__main__":
    raise SystemExit(main())

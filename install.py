#!/usr/bin/env python3
"""
Locenvor - Local User Installer / Updater / Uninstaller (stdlib-only).

Copies the application files into ~/.local/share/locenvor/ (respecting
$XDG_DATA_HOME), installs an executable launcher at ~/.local/bin/locenvor,
and optionally registers a freedesktop .desktop entry.

Preserves existing .venv/, config/, and logs/ when updating an existing install.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

SOURCE_DIR = Path(__file__).resolve().parent
APP_NAME = "locenvor"
COPY_FILES = ("core.py", "check_deps.py", "fast_checkDeps.py", "install.py", "LICENSE")
COPY_DIRS = ("convertion-interface",)
IGNORE_PATTERNS = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".DS_Store")


def default_data_home() -> Path:
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    if xdg:
        return Path(xdg).expanduser()
    return Path.home() / ".local" / "share"


def default_install_dir() -> Path:
    override = os.environ.get("LOCENVOR_INSTALL_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    return default_data_home() / APP_NAME


def default_bin_dir() -> Path:
    override = os.environ.get("LOCENVOR_BIN_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / ".local" / "bin"


def default_apps_dir() -> Path:
    override = os.environ.get("LOCENVOR_APPS_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    return default_data_home() / "applications"


def _confirm(prompt: str, default_yes: bool = True) -> bool:
    if not sys.stdin.isatty():
        return default_yes
    suffix = "[Y/n]" if default_yes else "[y/N]"
    try:
        answer = input(f"{prompt} {suffix}: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    if not answer:
        return default_yes
    return answer in {"y", "yes"}


def _path_contains(directory: Path) -> bool:
    target = directory.resolve()
    raw_path = os.environ.get("PATH", "")
    for entry in raw_path.split(os.pathsep):
        if not entry:
            continue
        try:
            if Path(entry).expanduser().resolve() == target:
                return True
        except OSError:
            continue
    return False


def _validate_source_tree() -> list[str]:
    missing: list[str] = []
    for rel in (*COPY_FILES, *COPY_DIRS):
        if not (SOURCE_DIR / rel).exists():
            missing.append(rel)
    return missing


def _copy_app_files(install_dir: Path) -> bool:
    """Copy allowlisted app files into install_dir while preserving user state."""
    is_update = install_dir.exists()
    install_dir.mkdir(parents=True, exist_ok=True)

    for rel_file in COPY_FILES:
        src = SOURCE_DIR / rel_file
        dest = install_dir / rel_file
        shutil.copy2(src, dest)

    for rel_dir in COPY_DIRS:
        src = SOURCE_DIR / rel_dir
        dest = install_dir / rel_dir
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(src, dest, ignore=IGNORE_PATTERNS)

    # Preserve existing .venv/, config/, and logs/; ensure empty dirs exist.
    (install_dir / "config").mkdir(parents=True, exist_ok=True)
    (install_dir / "logs").mkdir(parents=True, exist_ok=True)
    return is_update


def _write_launcher(bin_dir: Path, install_dir: Path, apps_dir: Path) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    launcher_path = bin_dir / APP_NAME
    script = (
        "#!/usr/bin/env python3\n"
        '"""Launcher for Locenvor (Offline Document Converter)."""\n\n'
        "import os\n"
        "import sys\n"
        "from pathlib import Path\n\n"
        f"INSTALL_DIR = Path({str(install_dir)!r})\n"
        'CORE_SCRIPT = INSTALL_DIR / "core.py"\n'
        'VENV_PYTHON = INSTALL_DIR / ".venv" / "bin" / "python"\n\n'
        "if not CORE_SCRIPT.is_file():\n"
        '    print(f"Error: Locenvor not found at {CORE_SCRIPT}", file=sys.stderr)\n'
        "    raise SystemExit(1)\n\n"
        'os.environ.setdefault("LOCENVOR_INSTALL_DIR", str(INSTALL_DIR))\n'
        'os.environ.setdefault("LOCENVOR_BIN_DIR", str(Path(__file__).resolve().parent))\n'
        f'os.environ.setdefault("LOCENVOR_APPS_DIR", {str(apps_dir)!r})\n\n'
        "python_bin = str(VENV_PYTHON) if VENV_PYTHON.is_file() else sys.executable\n"
        "os.execv(python_bin, [python_bin, str(CORE_SCRIPT), *sys.argv[1:]])\n"
    )
    launcher_path.write_text(script, encoding="utf-8")
    launcher_path.chmod(0o755)
    return launcher_path


def _desktop_exec_value(path: Path) -> str:
    raw = str(path)
    if any(ch in raw for ch in (' ', '\t', '"', "'", '\\')):
        escaped = raw.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return raw


def _write_desktop_entry(apps_dir: Path, launcher_path: Path) -> Path:
    apps_dir.mkdir(parents=True, exist_ok=True)
    desktop_path = apps_dir / f"{APP_NAME}.desktop"
    content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Locenvor\n"
        "Comment=Offline Local Document Converter\n"
        f"Exec={_desktop_exec_value(launcher_path)}\n"
        "Terminal=false\n"
        "Categories=Office;Utility;\n"
    )
    desktop_path.write_text(content, encoding="utf-8")
    return desktop_path


def run_install(args: argparse.Namespace) -> int:
    install_dir = Path(args.install_dir).expanduser().resolve()
    bin_dir = Path(args.bin_dir).expanduser().resolve()
    apps_dir = Path(args.applications_dir).expanduser().resolve()

    if SOURCE_DIR == install_dir:
        print(
            f"Error: Cannot install from the install directory itself ({install_dir}).",
            file=sys.stderr,
        )
        return 1

    missing = _validate_source_tree()
    if missing:
        print(
            f"Error: Missing expected project item(s): {', '.join(missing)}",
            file=sys.stderr,
        )
        return 1

    create_desktop = False
    if args.desktop:
        create_desktop = True
    elif args.no_desktop:
        create_desktop = False
    elif not args.yes and sys.stdin.isatty():
        create_desktop = _confirm("Create desktop app menu entry?", default_yes=True)

    action = "Update" if install_dir.exists() else "Install"
    print(f"{action} Locenvor:")
    print(f"  App dir:   {install_dir}")
    print(f"  Launcher:  {bin_dir / APP_NAME}")
    if create_desktop:
        print(f"  Desktop:   {apps_dir / f'{APP_NAME}.desktop'}")

    if not args.yes and not _confirm(f"Proceed to {action.lower()}?", default_yes=True):
        print("Cancelled.")
        return 0

    is_update = _copy_app_files(install_dir)
    launcher_path = _write_launcher(bin_dir, install_dir, apps_dir)
    desktop_path = _write_desktop_entry(apps_dir, launcher_path) if create_desktop else None

    print(f"\n{'Updated' if is_update else 'Installed'} Locenvor successfully.")
    if is_update:
        print("  Preserved existing .venv/, config/, and logs/ (if present).")
    print(f"  App dir:   {install_dir}")
    print(f"  Launcher:  {launcher_path}")
    if desktop_path is not None:
        print(f"  Desktop:   {desktop_path}")

    if not _path_contains(bin_dir):
        print(
            f"\nNote: {bin_dir} is not currently on your PATH.\n"
            '  Add this line to your shell profile (~/.bashrc or ~/.zshrc):\n'
            f'    export PATH="{bin_dir}:$PATH"'
        )

    print("\nUsage:")
    print("  locenvor                    # Launch Web UI detached (http://localhost:3000)")
    print("  locenvor --cli              # Interactive terminal CLI")
    print("  locenvor --menu             # Choose between CLI and Browser UI")
    print("  locenvor --web              # Run Web UI in foreground (logs in terminal)")
    print("  locenvor -i file.pdf -t docx  # One-liner conversion mode")
    print("  locenvor --uninstall          # Uninstall Locenvor cleanly")
    if not (install_dir / ".venv").exists():
        print("\nFirst run will launch interactive dependency setup inside the app directory.")
    return 0


def run_uninstall(args: argparse.Namespace) -> int:
    install_dir = Path(args.install_dir).expanduser().resolve()
    launcher_path = Path(args.bin_dir).expanduser().resolve() / APP_NAME
    desktop_path = Path(args.applications_dir).expanduser().resolve() / f"{APP_NAME}.desktop"

    if (install_dir / ".git").exists():
        print(
            f"Error: Refusing to uninstall a git repository ({install_dir}).",
            file=sys.stderr,
        )
        return 1

    existing: list[Path] = [p for p in (install_dir, launcher_path, desktop_path) if p.exists()]
    if not existing:
        print("Nothing to uninstall (no Locenvor installation found at those paths).")
        return 0

    print("The following items will be removed:")
    for path in existing:
        print(f"  - {path}")

    if not args.yes and not _confirm("Proceed with uninstall?", default_yes=False):
        print("Cancelled.")
        return 0

    for path in existing:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink()

    print("\nLocenvor uninstalled cleanly.")
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="install.py",
        description="Install, update, or uninstall Locenvor for the current Linux user.",
    )
    parser.add_argument(
        "--install-dir",
        default=str(default_install_dir()),
        metavar="PATH",
        help=f"Application install directory (default: {default_install_dir()}).",
    )
    parser.add_argument(
        "--bin-dir",
        default=str(default_bin_dir()),
        metavar="PATH",
        help=f"Directory for the 'locenvor' launcher (default: {default_bin_dir()}).",
    )
    parser.add_argument(
        "--applications-dir",
        default=str(default_apps_dir()),
        metavar="PATH",
        help=f"Directory for the .desktop entry (default: {default_apps_dir()}).",
    )
    desktop_group = parser.add_mutually_exclusive_group()
    desktop_group.add_argument(
        "--desktop",
        action="store_true",
        help="Create the freedesktop .desktop app menu entry.",
    )
    desktop_group.add_argument(
        "--no-desktop",
        action="store_true",
        help="Skip creating the .desktop app menu entry.",
    )
    parser.add_argument(
        "--uninstall",
        action="store_true",
        help="Remove the installed application, launcher, and .desktop entry.",
    )
    parser.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="Skip confirmation prompts.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.uninstall:
        return run_uninstall(args)
    return run_install(args)


if __name__ == "__main__":
    raise SystemExit(main())

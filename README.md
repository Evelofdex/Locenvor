# Locenvor

A 100% offline, local Linux document converter with a browser UI (`http://localhost:3000`) and a terminal CLI.

No files ever leave your machine.

## Supported Formats

Convert across 5 format groups:

- **Word:** `.docx`, `.doc`
- **Excel:** `.xlsx`, `.xls`
- **PowerPoint:** `.pptx`, `.ppt`
- **PDF:** `.pdf` (includes offline OCR for scanned documents)
- **Images:** `.png`, `.jpg`, `.webp`, `.tiff`, `.bmp`

For `PDF -> DOCX`, Locenvor supports both **Classic** (`pdf2docx`) and **ML Hybrid** (PyMuPDF + offline ONNX layout) engines.

## Install

```bash
git clone https://github.com/Evelofdex/Locenvor.git
cd Locenvor
python3 install.py
```

`install.py` installs Locenvor for the current user (no `sudo` needed):

- App files: `~/.local/share/locenvor/`
- Launcher: `~/.local/bin/locenvor`
- App menu entry: `~/.local/share/applications/locenvor.desktop` (skip with `--no-desktop`)

On the first run, Locenvor interactively checks and offers to install required Linux packages, fonts, and Python libraries inside a local `.venv` (supports `pacman`, `apt-get`, `dnf`, and `zypper`).

Re-running `python3 install.py` updates app files while preserving your `.venv/`, `config/`, and `logs/`.

You can also run it straight from the cloned repo without installing:

```bash
python3 core.py
```

## Usage

### Launch Modes

```bash
locenvor          # Open Local Web UI in background (http://localhost:3000)
locenvor --cli    # Open interactive terminal CLI
locenvor --menu   # Choose between CLI and Browser UI
locenvor --web    # Run Local Web UI in foreground (terminal logs)
locenvor --help   # Show all flags and options
```

In the Web UI:
- Drop or select a file (file type is auto-detected, or click **Select file type manually**).
- Pick an output format (and engine mode when converting `PDF -> DOCX` or `Image -> DOCX`), then download the result manually.
- Toggle **Light / Dark mode** next to **Close site** (saved to `config/settings.json`).
- Click **Close site** or simply close the browser tab—the local server stops automatically.

### One-Liner CLI

```bash
# Single conversion
locenvor -i report.pdf -t docx

# PDF -> DOCX using the offline ML Hybrid engine
locenvor -i paper.pdf -t docx --pdf-mode ml -o out/

# Image -> DOCX (embed image instead of OCR)
locenvor -i scan.png -t docx --image-docx-mode embed

# Convert to multiple formats (or 'all')
locenvor -i slides.pptx -t pdf png
locenvor -i notes.docx -t all -o output/

# Overwrite existing files and suppress progress output
locenvor -i report.pdf -t png --overwrite -q
```

## Uninstall

```bash
locenvor --uninstall
```

Or from the cloned repo:

```bash
python3 install.py --uninstall
```

## License

- **Locenvor:** GNU Affero General Public License v3.0 — see [LICENSE](LICENSE).
- **Bundled web fonts (`Montserrat`, `Inter`):** SIL Open Font License 1.1 — see `convertion-interface/local-website/static/fonts/`.

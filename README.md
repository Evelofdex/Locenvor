![Locenvor — Offline, Local, Private Document Converter](assets/readme/locenvor-banner.png)

A 100% offline, local Linux document converter with a browser UI and a terminal CLI, a choice to operate Locenvor with your way

and the most important thing about this, it is free and private, which no files ever leave your machine and get read by others

## Supported Formats

Convert across 5 format groups

- **Word:** `.docx`, `.doc`
- **Excel:** `.xlsx`, `.xls`
- **PowerPoint:** `.pptx`, `.ppt`
- **PDF:** `.pdf` (includes offline OCR for scanned documents)
- **Images:** `.png`, `.jpg`, `.webp`, `.tiff`, `.bmp`

For `PDF -> DOCX`, Locenvor supports both **Classic** (`pdf2docx`) and **ML Hybrid** (PyMuPDF + offline ONNX layout) engines.

### "Classic and ML Hybrid? Whats the difference?"

Classic one basically uses pdf2docx library with Locenvor's calibrated script to convert `.pdf` to `.docx`.

While the *ML Hybrid* basically doing the same but with a lightweight ML(Machine Learning)'s help to change the conversion from `.pdf` to `.docx`.

### "Why do you even need an ML to help with the converting?"

Because you have such complicated PDF documents thats why

(joke aside, those huge sites of online converters mostly use similar method by using ML for more accurate conversion, and here Locenvor use the same method to get as much accurate conversion as possible while being an offline and light converter)

## Install

```bash
git clone https://github.com/Evelofdex/Locenvor.git
cd Locenvor
python3 install.py
```

## What it does

It basically copying this current folder's files into these folders of yours:
- App files: `~/.local/share/locenvor/`
- Launcher: `~/.local/bin/locenvor`
- App menu entry: `~/.local/share/applications/locenvor.desktop` 

which now you dont need to go into that Locenvor repo folder to run Locenvor

## so, after installing, the usage

simply run this inside your terminal and Locenvor should appear within your default browser
```bash
locenvor
```

On the first run, Locenvor interactively checks and offers to install required Linux packages, fonts, and Python libraries inside a local `.venv` (supports `pacman`, `apt-get`, `dnf`, and `zypper`).

dont worry, it wont install malicious malware or unintended telemetry stuff 

and IF Locenvor somehow not appear inside your default browser, try typing:
```text
http://localhost:3000
```

into your browser right after running `locenvor`, try running it with:

```bash
locenvor --web
```
to see if theres any error

and if you cant tell what it is, you may contact me by telling me whats going on via Discord. The link is at my profile page https://github.com/Evelofdex

scroll down and just click the Discord button

## Updating

Locenvor is still in development and cant be really called "stable" at the moment knowing there might be issues across other Linux distribution, so... when you plan to update Locenvor, simply clone this repo again and run the `install.py` script

```bash
git clone https://github.com/Evelofdex/Locenvor.git
cd Locenvor
python3 install.py
```

Or just `git pull` within the Locenvor repo folder directly(which pulls the latest commit) and then run `python3 install.py`, whichever works for you, thats fine

And yes, `install.py` overwrites everything within:

- `~/.local/share/locenvor/`
- `~/.local/bin/locenvor`
- `~/.local/share/applications/locenvor.desktop`

which basically replace the old files with the new one, but dont worry your `.venv/`, `config/`, and `logs/` wont be replaced, so you wont need to reinstall things from the beginning or those settings of yours

### "But I want to try it first before installing"

Well, sure, just go into the Locenvor folder repo you just clone, and run the core

```bash
python3 core.py
```

it will run just the same as running `locenvor` after installation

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
![Locenvor — auto detect file type](assets/readme/drop-files.gif)

- Pick an output format (and engine mode when converting `PDF -> DOCX` or `Image -> DOCX`), then download the result manually.
![Locenvor — pick up format](assets/readme/pick-output-format.gif)

- Toggle **Light / Dark mode** next to **Close site** (saved to `config/settings.json`).
- Click **Close site** or simply close the browser tab—the local server stops automatically.
![Locenvor — light and dark theme](assets/readme/theme-modes.gif)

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

## "Can my AI Agent use Locenvor?"

Yes they can! Whether it's Claude Code, Antigravity, Codex, Hermes, or whatever agent you have out there

Locenvor includes a ready-to-use Agent Skill at [`skills/locenvor/SKILL.md`](skills/locenvor/SKILL.md).

Copy the `skills/locenvor/` folder into your agent's skills directory (for example `~/.agents/skills/locenvor/`, `~/.gemini/config/skills/locenvor/`, or project-local `.agents/skills/locenvor/`) so your AI agent can run Locenvor's offline one-liner CLI directly.

...Or if you dont know where to copy this skill at, just tell your agent:
```text
I have installed Locenvor so refer to https://github.com/Evelofdex/Locenvor.git and copy the skills/locenvor/ folder into your global skills directory so you can use Locenvor's offline CLI whenever I ask you to convert documents or images
```

### **Note:**
Locenvor's future update MIGHT have improvements, bug fixes, script changes, or even a new feature so, everytime you update Locenvor, tell your agent to check/update their SKILL about Locenvor

or just simply copy this prompt and paste it to them:
```text
I have updated Locenvor and I want you to see if theres any changes about the Locenvor's SKILL AI agent, so refer to https://github.com/Evelofdex/Locenvor.git and then compare your current Locenvor SKILL with the newest one, if theres nothing new, tell me its all good nothing changed, but if something did change, then update your own Locenvor's SKILL with the newest one
```

## Uninstall

If you dont want Locenvor to be your desired local document converter which is... fine.. I guess

Simply run this
```bash
locenvor --uninstall
```

Or from the cloned repo:

```bash
python3 install.py --uninstall
```

> **Note about external programs:** Uninstalling Locenvor removes its app files, launcher, `.desktop` entry, and local `.venv` Python libraries, **but does not automatically remove the system-level external programs** that Locenvor installed during first-time setup. Because these external tools take up noticeably more disk space than the Python libraries, you will need to uninstall them manually via your distro's package manager (`pacman`, `apt`, `dnf`, or `zypper`) if you no longer need them:
> - **LibreOffice** (`libreoffice` / `libreoffice-fresh` / `libreoffice-still`)
> - **Tesseract OCR** (`tesseract` / `tesseract-ocr` and English data `tesseract-data-eng` / `tesseract-ocr-eng`)
> - **Ghostscript** (`ghostscript`)
> - *(Optional)* **Metric-compatible fonts** if installed during setup (`Liberation`, `Carlito`, `Caladea`, `DejaVu`, `Noto`)

## License

- **Locenvor:** GNU Affero General Public License v3.0 — see [LICENSE](LICENSE).
- **Bundled web fonts (`Montserrat`, `Inter`):** SIL Open Font License 1.1 — see `convertion-interface/local-website/static/fonts/`.

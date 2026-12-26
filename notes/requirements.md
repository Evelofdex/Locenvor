# Offline Document Converter — Requirements & Dependencies

## Scope & Target Environment
- **Platform:** Linux only (assuming end users start with **zero pre-installed dependencies**).
- **Mode:** 100% offline / local processing (no external APIs, subscriptions, or uploads).
- **Interconnected Formats:**
  - **Word:** `.docx`, `.doc`
  - **Excel:** `.xlsx`, `.xls`
  - **PowerPoint:** `.pptx`, `.ppt`
  - **PDF:** `.pdf` (digital and scanned)
  - **Images:** `.png`, `.jpg`/`.jpeg`, `.webp`, `.tiff`, `.bmp`

---

## 1. Runtime & Environment
| Tool | Requirement | Purpose |
| :--- | :---: | :--- |
| **Python (`3.11`–`3.13`)** | Required | Runs the core application and conversion libraries (`3.12`/`3.13` recommended for binary wheel compatibility with `pdf2docx` and `onnxruntime`). |
| **`uv`** *(or `venv` + `pip`)* | Required | Reproducible, isolated Python environment and dependency management. |

---

## 2. External Linux Programs & System Packages
These cannot be installed purely via `pip` and must be provided by the distro package manager, an installer script, or bundled (e.g., Docker / AppImage).

| Program / Package | Required? | Purpose |
| :--- | :---: | :--- |
| **LibreOffice** (`soffice`: Writer, Calc, Impress) | **Yes** | Renders `DOCX`/`DOC`, `XLSX`/`XLS`, and `PPTX`/`PPT` to accurate `PDF`, and normalizes legacy `.doc`/`.xls`/`.ppt` files to modern OOXML formats. |
| **Linux Metric-Compatible Fonts** (`Liberation`, `Carlito`, `Caladea`, `DejaVu`, `Noto`) | **Yes** | Prevents broken text wrapping, layout shifts, and missing glyphs when LibreOffice exports Office documents to PDF on minimal Linux systems. |
| **Tesseract OCR** (`tesseract` + language packs e.g. `eng`) | **If OCR** | Extracts text from scanned PDFs and images. *(Can be replaced by the pure-Python wheel `rapidocr-onnxruntime` below to avoid an OS binary.)* |
| **Ghostscript** (`gs`) | Optional | Aggressive PDF compression presets (`/screen`, `/ebook`, `/printer`). |
| **Poppler** (`pdftoppm`, `pdftotext`) | Optional | Fallback PDF rasterizer/text extractor *(not strictly needed if using `PyMuPDF`)*. |

### Distro Package Reference
- **Arch Linux (`pacman`):** `libreoffice-fresh` (or `libreoffice-still`), `ttf-liberation`, `ttf-carlito`, `ttf-caladea`, `ttf-dejavu`, `noto-fonts`, `tesseract`, `tesseract-data-eng`, `ghostscript`
- **Debian / Ubuntu (`apt`):** `libreoffice-writer`, `libreoffice-calc`, `libreoffice-impress`, `fonts-liberation`, `fonts-crosextra-carlito`, `fonts-crosextra-caladea`, `fonts-dejavu`, `fonts-noto-core`, `tesseract-ocr`, `tesseract-ocr-eng`, `ghostscript`
- **Fedora (`dnf`):** `libreoffice-writer`, `libreoffice-calc`, `libreoffice-impress`, `liberation-fonts`, `google-crosextra-carlito-fonts`, `google-crosextra-caladea-fonts`, `dejavu-sans-fonts`, `tesseract`, `tesseract-langpack-eng`, `ghostscript`

---

## 3. Python Libraries (Self-Contained Wheels)

### Core Conversion Engine (Required)
| Library | Purpose |
| :--- | :--- |
| **`pymupdf` (`fitz`)** | Bundles the C MuPDF engine; handles `PDF -> Images`, `Images -> PDF`, text/image/table extraction, and PDF merge/split/rotate. |
| **`pillow`** | `Image <-> Image` conversion (`PNG`, `JPG`, `WEBP`, `TIFF`, `BMP`), resizing, DPI handling, and RGBA/CMYK $\rightarrow$ RGB normalization. |
| **`pdf2docx`** | Reconstructs digital `PDF -> DOCX` (paragraphs, fonts, tables, embedded images). |
| **`python-docx`** | Direct reading and generation of `.docx` files. |
| **`openpyxl`** | Direct reading and generation of `.xlsx` files. |
| **`python-pptx`** | Direct reading and generation of `.pptx` files. |
| **`pdfplumber`** | Structured table detection/extraction for `PDF -> XLSX`. |

### OCR & PDF Extras (Recommended / Optional)
| Library | Purpose |
| :--- | :--- |
| **`pytesseract`** + **`ocrmypdf`** | Python wrapper for system Tesseract + creating searchable PDFs from scanned pages. |
| **`rapidocr-onnxruntime`** | Alternative pure-wheel OCR engine (zero OS binary dependency). |
| **`img2table`** | Detects spreadsheet grids in images/scanned PDFs for `Images/PDF -> XLSX`. |
| **`pikepdf`** *(or `pypdf`)* | PDF object-stream compression, encryption/decryption, and metadata editing (bundles C++ `qpdf`). |
| **`img2pdf`** | Losslessly wraps JPEG/PNG images into PDF pages without re-encoding. |

---

## 4. Interface Layer *(Choose Based on UI Architecture)*
- **Local Web App (iLovePDF-style):** `fastapi`, `uvicorn`, `python-multipart` + frontend (plain HTML/CSS/JS or Vite/React)
- **CLI:** `typer` (or `click`) + `rich`
- **Native Desktop GUI:** `PySide6` or `PyQt6`

---

## 5. Format Interconnection Strategy (5×5 Matrix)

1. **Hub via PDF (Visual / Layout Preserving):**
   - `DOCX / XLS(X) / PPTX -> PDF`: **LibreOffice**
   - `DOCX / XLS(X) / PPTX -> Images`: **LibreOffice** ($\rightarrow$ `PDF`) + **PyMuPDF** ($\rightarrow$ `Images`)
   - `PDF -> Images`: **PyMuPDF**
   - `Images -> PDF`: **PyMuPDF** / **img2pdf** / **Pillow** (+ optional OCR layer)
2. **Reconstruction / Extraction (`PDF` & `Images` $\rightarrow$ Editable Office):**
   - `PDF -> DOCX`: **pdf2docx** (+ **OCR** first if scanned)
   - `PDF -> XLSX`: **pdfplumber** / **PyMuPDF** $\rightarrow$ **openpyxl** (+ **OCR** if scanned)
   - `PDF -> PPTX`: **PyMuPDF** $\rightarrow$ **python-pptx** (1 slide per page)
   - `Images -> DOCX`: **python-docx** (embed image or **OCR** text into paragraphs)
   - `Images -> PPTX`: **Pillow** + **python-pptx** (1 fitted image per slide)
   - `Images -> XLSX`: **OCR** + **img2table** $\rightarrow$ **openpyxl**
3. **Office $\leftrightarrow$ Office (Semantic Extraction vs. Visual Hub):**
   - `DOCX <-> XLSX`: **python-docx** $\leftrightarrow$ **openpyxl** (tables/rows)
   - `DOCX <-> PPTX`: **python-docx** $\leftrightarrow$ **python-pptx** (headings/slides, or via `PDF` for visual fidelity)
   - `XLSX <-> PPTX`: **openpyxl** $\leftrightarrow$ **python-pptx** (tables/sheets, or via `PDF` for visual fidelity)
4. **Within-Group:**
   - `Images <-> Images`: **Pillow**
   - Legacy `.doc`/`.xls`/`.ppt` $\leftrightarrow$ Modern `.docx`/`.xlsx`/`.pptx`: **LibreOffice**

---

## 6. Distribution Options ("Zero User Dependencies")
- **Docker / Podman:** Single reproducible container bundling Linux libs, LibreOffice, fonts, OCR, Python, and the app.
- **Bootstrap Installer Script:** Detects the distro (`pacman`/`apt`/`dnf`), installs system packages + fonts, and provisions a `uv` virtual environment.
- **AppImage / Flatpak:** Self-contained Linux desktop package.

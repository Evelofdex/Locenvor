# Offline Document Converter — Requirements & Dependencies

## Scope & Target Environment
- **Platform:** Linux only (assuming end users start with **zero pre-installed dependencies**).
- **Mode:** 100% offline / local processing (no external APIs, subscriptions, or uploads).
- **Interconnected Formats:**
  - **Word:** `.docx`, `.doc`
  - **Excel:** `.xlsx`, `.xls`
  - **PowerPoint:** `.pptx`, `.ppt`
  - **PDF:** `.pdf` (digital, scanned, merge/split/compress/OCR)
  - **Images:** `.png`, `.jpg`/`.jpeg`, `.webp`, `.tiff`, `.bmp`

All dependencies below are **required** (one recommended, non-redundant tool per capability; Tesseract is standardized as the single OCR engine).

---

## 1. Runtime & Environment
| Tool | Purpose |
| :--- | :--- |
| **Python (`3.11`–`3.13` recommended)** + `venv` | Runs the core application and isolated virtual environment (`uv` is used automatically if installed, otherwise falls back to `python3 -m venv` + `pip`). |

---

## 2. External Linux Programs & System Packages
Cannot be installed purely via `pip`; installed via the distro package manager (`pacman`/`apt-get`/`dnf`/`zypper`) or bundled (Docker / AppImage).

| Program / Package | Purpose |
| :--- | :--- |
| **LibreOffice** (`soffice`: Writer, Calc, Impress) | Renders `DOCX`/`DOC`, `XLSX`/`XLS`, and `PPTX`/`PPT` to accurate `PDF`, and upgrades legacy `.doc`/`.xls`/`.ppt` to modern OOXML formats. |
| **Tesseract OCR** (`tesseract`) | Single offline OCR engine for scanned PDFs and images (powers `pytesseract`, `ocrmypdf`, and `img2table`). |
| **Tesseract English Data (`eng`)** | English OCR language model for Tesseract. |
| **Ghostscript** (`gs`) | PDF compression presets (`/screen`, `/ebook`, `/printer`) and PDF optimization (also used by `ocrmypdf`). |
| **Linux Metric-Compatible Fonts** (`Liberation`, `Carlito`, `Caladea`, `DejaVu`, `Noto`) | Prevents broken text wrapping, layout shifts, and missing glyphs when LibreOffice exports Office documents to PDF. |

### Distro Package Reference
- **Arch Linux (`pacman`):** `python`, `libreoffice-fresh`, `tesseract`, `tesseract-data-eng`, `ghostscript`, `ttf-liberation`, `ttf-carlito`, `ttf-caladea`, `ttf-dejavu`, `noto-fonts`
- **Debian / Ubuntu (`apt-get`):** `python3`, `python3-venv`, `python3-pip`, `libreoffice-writer`, `libreoffice-calc`, `libreoffice-impress`, `tesseract-ocr`, `tesseract-ocr-eng`, `ghostscript`, `fonts-liberation`, `fonts-crosextra-carlito`, `fonts-crosextra-caladea`, `fonts-dejavu`, `fonts-noto-core`
- **Fedora (`dnf`):** `python3`, `python3-pip`, `libreoffice-writer`, `libreoffice-calc`, `libreoffice-impress`, `tesseract`, `tesseract-langpack-eng`, `ghostscript`, `liberation-fonts`, `google-crosextra-carlito-fonts`, `google-crosextra-caladea-fonts`, `dejavu-sans-fonts`, `google-noto-sans-fonts`
- **openSUSE (`zypper`):** `python3`, `python3-pip`, `libreoffice-writer`, `libreoffice-calc`, `libreoffice-impress`, `tesseract-ocr`, `tesseract-ocr-traineddata-english`, `ghostscript`, `liberation-fonts`, `google-carlito-fonts`, `google-caladea-fonts`, `dejavu-fonts`, `google-noto-sans-fonts`

---

## 3. Python Libraries (Installed in `.venv`)
| Library | Module | Purpose |
| :--- | :--- | :--- |
| **`pymupdf`** | `fitz` | `PDF -> Images`, PDF text/image extraction, merge/split/rotate/page ops. |
| **`pillow`** | `PIL` | `Image <-> Image` (`PNG`, `JPG`, `WEBP`, `TIFF`, `BMP`), resize, DPI, RGBA/CMYK $\rightarrow$ RGB normalization. |
| **`img2pdf`** | `img2pdf` | Lossless `Images -> PDF` wrapping without JPEG re-encoding. |
| **`pdf2docx`** | `pdf2docx` | Digital `PDF -> DOCX` layout reconstruction. |
| **`python-docx`** | `docx` | Direct reading and generation of `.docx` files. |
| **`openpyxl`** | `openpyxl` | Direct reading and generation of `.xlsx` files. |
| **`python-pptx`** | `pptx` | Direct reading and generation of `.pptx` files. |
| **`pdfplumber`** | `pdfplumber` | Structured table detection/extraction for digital `PDF -> XLSX`. |
| **`pikepdf`** | `pikepdf` | `qpdf`-backed PDF encryption, metadata editing, and object-stream compression. |
| **`pytesseract`** | `pytesseract` | Python wrapper for Tesseract OCR (`Images` / scanned `PDF` $\rightarrow$ text/`DOCX`). |
| **`ocrmypdf`** | `ocrmypdf` | Turns scanned image-only PDFs into searchable PDFs (invisible text layer). |
| **`img2table`** | `img2table` | Detects spreadsheet tables/grids in images and scanned PDFs for `Images/PDF -> XLSX`. |

---

## 4. Format Interconnection Strategy (5×5 Matrix)

1. **Hub via PDF (Visual / Layout Preserving):**
   - `DOCX / XLS(X) / PPTX -> PDF`: **LibreOffice**
   - `DOCX / XLS(X) / PPTX -> Images`: **LibreOffice** ($\rightarrow$ `PDF`) + **PyMuPDF** ($\rightarrow$ `Images`)
   - `PDF -> Images`: **PyMuPDF**
   - `Images -> PDF`: **img2pdf** / **Pillow** (+ **ocrmypdf** for searchable PDF)
2. **Reconstruction / Extraction (`PDF` & `Images` $\rightarrow$ Editable Office):**
   - `PDF -> DOCX`: **pdf2docx** (+ **ocrmypdf** first if scanned)
   - `PDF -> XLSX`: **pdfplumber** $\rightarrow$ **openpyxl** (+ **img2table** + **Tesseract** if scanned)
   - `PDF -> PPTX`: **PyMuPDF** $\rightarrow$ **python-pptx** (1 slide per page)
   - `Images -> DOCX`: **python-docx** (embed image or **pytesseract** OCR into paragraphs)
   - `Images -> PPTX`: **Pillow** + **python-pptx** (1 fitted image per slide)
   - `Images -> XLSX`: **img2table** + **Tesseract** $\rightarrow$ **openpyxl**
3. **Office $\leftrightarrow$ Office:**
   - `DOCX <-> XLSX`: **python-docx** $\leftrightarrow$ **openpyxl** (tables/rows)
   - `DOCX <-> PPTX`: **python-docx** $\leftrightarrow$ **python-pptx** (headings/slides, or via `PDF` for visual fidelity)
   - `XLSX <-> PPTX`: **openpyxl** $\leftrightarrow$ **python-pptx** (tables/sheets, or via `PDF` for visual fidelity)
4. **Within-Group & PDF Utilities:**
   - `Images <-> Images`: **Pillow**
   - Legacy `.doc`/`.xls`/`.ppt` $\leftrightarrow$ Modern `.docx`/`.xlsx`/`.pptx`: **LibreOffice**
   - PDF Merge / Split / Rotate / Encrypt / Compress / OCR: **PyMuPDF** + **pikepdf** + **Ghostscript** + **ocrmypdf**

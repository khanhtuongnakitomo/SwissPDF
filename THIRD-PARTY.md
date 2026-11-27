# Third-party components

SwissPDF uses the following projects. The portable distribution retains the notices from the included runtimes and installed Python packages.

| Component | Role | Project and notices |
| --- | --- | --- |
| Tauri | Rust desktop shell and native dialogs | [Tauri](https://github.com/tauri-apps/tauri), MIT or Apache-2.0 |
| LibreOffice 26.8.3.1 | Writer, Calc, Impress, Draw, and Office format filters | [LibreOffice](https://www.libreoffice.org/about-us/licenses/), see LibreOffice/LICENSE.html, license.txt, and NOTICE in the portable bundle. [Source archives for this build](https://downloadarchive.documentfoundation.org/libreoffice/old/26.8.3.1/src/) |
| CPython 3.11.15 | Runs the document helpers | [Python](https://www.python.org/), see runtime/LICENSE.txt. [CPython source](https://github.com/python/cpython/tree/v3.11.15) |
| PyMuPDF 1.27.2.3 and MuPDF 1.27.2 | PDF rendering, page editing, PDF text and tables, OCR integration | [PyMuPDF](https://github.com/pymupdf/PyMuPDF), AGPL-3.0 open-source edition. [PyMuPDF source archive](https://files.pythonhosted.org/packages/22/32/708bedc9dde7b328d45abbc076091769d44f2f24ad151ad92d56a6ec142b/pymupdf-1.27.2.3.tar.gz) · [MuPDF source archive](https://mupdf.com/downloads/archive/mupdf-1.27.2-source.tar.gz) |
| Pillow | Image loading and conversion | [Pillow](https://github.com/python-pillow/Pillow), see package license |
| Tesseract English trained data | Offline English text recognition | [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast/tree/4.1.0), Apache-2.0 |
| python-docx, python-pptx, openpyxl, docxcompose | Office file creation and editing | [python-docx](https://github.com/python-openxml/python-docx), [python-pptx](https://github.com/scanny/python-pptx), [openpyxl](https://openpyxl.readthedocs.io/), [docxcompose](https://github.com/4teamwork/docxcompose) |
| DM Sans | Bundled interface typeface | [DM Sans](https://github.com/google/fonts/tree/main/ofl/dmsans), SIL Open Font License, see licenses/OFL.txt |

Exact Python package versions are recorded in engine/requirements.lock in the source tree. The Rust and frontend dependency versions are recorded in src-tauri/Cargo.lock and package-lock.json. The app uses the Windows system WebView2 runtime.


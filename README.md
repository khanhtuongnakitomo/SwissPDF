# SwissPDF

SwissPDF is a local Windows desktop app with 34 tools for Office files, PDFs, and images. You can batch-convert Word documents and spreadsheets to PDF, combine scans, edit or redact PDF pages, and open the result in LibreOffice. Your files stay on your computer.

![SwissPDF tool library on Windows](docs/swisspdf-windows.png)

The interface uses Tauri and Rust with Windows WebView2. A local worker runs the document engines on demand. The [Windows build instructions](#build-from-source-on-windows-x64) produce a portable folder you can launch with **App/SwissPDF.exe**.

## Using SwissPDF

1. Pick a tool from the library, or search for a task such as **Merge PDFs** or **Cut Office pages**.
2. Drop your files into the tool or use the file picker. Set the order and options. For Office documents, choose **Load page preview** to see the printed layout.
3. Choose **Run tool**. Results save beside the first input unless you choose a destination folder. Existing names receive a numbered suffix. You can open the result or its folder from the app.

For a batch, open **Convert Office files**, add several documents, workbooks, or presentations, and choose one output format. Each input produces its own file. A failed batch leaves the destination untouched.

Use **Office editor** to start a document, spreadsheet, or presentation, or open an existing file in the bundled LibreOffice. PDF files opened through the editor use Draw. Choosing **Open** on an Office result also uses the bundled editor. Saving from the interactive editor follows LibreOffice's normal Save and Save As behavior.

## Included tools

| Files | Work you can do |
| --- | --- |
| Word, Excel, PowerPoint, OpenDocument | Convert within and between the three families. Export to PDF, DOCX, XLSX, PPTX, ODT, ODS, ODP, DOC, XLS, PPT, RTF, TXT, CSV, or TSV. Cut selected printed pages into a PDF. |
| Word | Combine DOCX files, extract selected paragraphs and tables, or split a document by body item count. To cut by printed page, use **Cut Office pages**. |
| Excel | Extract and split worksheets, combine visible sheets as saved values, or export each worksheet separately. |
| PowerPoint | Extract slides, reorder a deck, or split it into smaller presentations. |
| Visio, Publisher, Draw | Import VSD, VSDX, PUB, or ODG drawings and export to PDF. Imported drawings can also be saved as ODG. |
| PDF | Merge, split, extract, delete, reorder, and rotate pages. Replace or add text, number pages, add a watermark, redact text or a rectangle, compress, and add or remove password protection. Unlocking requires the current password. |
| PDFs and images | Combine PNG, JPEG, WebP, BMP, TIFF, or GIF images into a PDF. Export PDF pages or convert pictures to PNG, JPEG, WebP, TIFF, or BMP. Run English OCR on a scanned PDF. |
| PDF to Office | Rebuild selectable text and detected tables into editable DOCX, XLSX, or PPTX. **PDF to slide images** keeps each page's appearance as an image. |

**Conversion fidelity.** Native Office conversions use LibreOffice. Fonts and layout can vary by machine. Cross-family conversions reconstruct text and tables. A chart, macro, spreadsheet formula, or animation has no general equivalent in another document family. For a visual copy, use PDF. Redaction produces a flattened PDF and removes text selection, forms, and links. For a searchable scan, run OCR before exporting to editable Office.

## Portable files

Windows x64 needs the Edge WebView2 runtime and the x64 Visual C++ v14 Redistributable. [WebView2 runtime](https://developer.microsoft.com/en-us/microsoft-edge/webview2/) · [Microsoft Visual C++ runtime](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist)

Keep the executable with its **runtime**, **engine**, **tessdata**, and **LibreOffice** folders. The native shell starts the document helper on demand. The tools process files locally. In-session job history clears when the app closes.

The bundled LibreOffice includes English and Vietnamese interface/proofing resources. The app can also use an existing LibreOffice installation. To build a smaller distribution on a machine with LibreOffice installed, package into a fresh App folder and omit the optional LibreOffice copy. You can set the `SWISSPDF_SOFFICE` environment variable to the full path of `program/soffice.com` for a custom location.

## Build from source on Windows x64

Use Node.js 22.12 or later, 64-bit Python 3.11, and Rust with the Microsoft C++ desktop build tools. Install LibreOffice for native Office rendering or supply a portable LibreOffice tree. [Tauri Windows prerequisites](https://v2.tauri.app/start/prerequisites/) · [LibreOffice](https://www.libreoffice.org/download/download-libreoffice/)

From the project folder in PowerShell, run these commands.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r engine/requirements.lock
npm.cmd ci
npm.cmd run build
.\scripts\build-rust.ps1
.\.venv\Scripts\python.exe scripts/package.py --libreoffice "C:\Program Files\LibreOffice"
.\App\SwissPDF.exe
```

The packaging step fetches and verifies the pinned English OCR model if missing. For source development use `.\scripts\build-rust.ps1 -Dev`. Run the engine integration checks with `.\.venv\Scripts\python.exe -m unittest discover -s engine -p "test_*.py" -v`. Set `SWISSPDF_TESSDATA` to the directory containing `eng.traineddata` for the OCR test and `SWISSPDF_SOFFICE` when using a portable Office engine.

The interface lives in `ui`, the Tauri shell in `src-tauri`, and the document operations in `engine`. See [third-party components](THIRD-PARTY.md) for the engine sources.

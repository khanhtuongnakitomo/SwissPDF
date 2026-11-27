"""Local Office conversion and document assembly for SwissPDF."""

from __future__ import annotations

import csv
import io
import os
import re
import shutil
import signal
import subprocess
import tempfile
import textwrap
from dataclasses import dataclass, field
from pathlib import Path


FAMILIES = {
    "word": ("docx", "doc", "odt", "rtf", "txt", "docm", "dotx", "ott", "fodt"),
    "sheet": ("xlsx", "xls", "ods", "csv", "tsv", "xlsm", "xlsb", "xltx", "ots", "fods"),
    "slides": ("pptx", "ppt", "odp", "pptm", "pps", "ppsx", "potx", "otp", "fodp"),
}
FAMILY = {ext: family for family, extensions in FAMILIES.items() for ext in extensions}
CANONICAL = {"word": "docx", "sheet": "xlsx", "slides": "pptx"}
TARGETS = ["pdf", "docx", "xlsx", "pptx", "odt", "ods", "odp", "doc", "xls", "ppt", "rtf", "txt", "csv", "tsv"]
FILTERS = {
    "docx": "Office Open XML Text", "doc": "MS Word 97", "odt": "writer8",
    "rtf": "Rich Text Format", "txt": "Text (encoded):UTF8",
    "xlsx": "Calc Office Open XML", "xls": "MS Excel 97", "ods": "calc8",
    "pptx": "Impress Office Open XML", "ppt": "MS PowerPoint 97", "odp": "impress8", "odg": "draw8",
}
PDF_FILTERS = {"word": "writer_pdf_Export", "sheet": "calc_pdf_Export", "slides": "impress_pdf_Export", "draw": "draw_pdf_Export"}
INPUTS = list(FAMILY)
DRAW_INPUTS = ["vsdx", "vsd", "pub", "odg"]


def _target(choices):
    return {"key": "target", "label": "Save as", "type": "select", "choices": choices, "default": choices[0]}


def _operation(key, title, description, category, inputs, output, options=(), note="", multiple=False):
    return {"id": key, "title": title, "description": description, "category": category,
            "inputs": inputs, "multiple": multiple, "minFiles": 2 if multiple else 1,
            "options": list(options), "output": output, "note": note}


def operations():
    convert = _operation("convert-office", "Convert Office files",
                         "Convert documents, workbooks, and presentations, or export them to PDF.",
                         "Convert", INPUTS, "target", [_target(TARGETS)],
                         "PDF and native Office exports use LibreOffice. Between Office families, editable text and tables are rebuilt. Graphics, macros, and layout can change. For a workbook with several sheets, use Export workbook sheets to get a CSV for each one.")
    convert["targetsByInput"] = {ext: [item for item in TARGETS if item != ext] for ext in INPUTS}
    convert.update(multiple=True, minFiles=1)
    drawing = _operation("convert-drawing", "Convert Visio and Publisher", "Save a diagram or publication as a PDF or editable OpenDocument drawing.",
                         "Convert", DRAW_INPUTS, "target", [_target(["pdf", "odg"])],
                         "LibreOffice Draw imports the source layout. Use ODG to continue editing in Draw.")
    drawing["targetsByInput"] = {ext: ["pdf"] if ext == "odg" else ["pdf", "odg"] for ext in DRAW_INPUTS}
    return [
        convert,
        drawing,
        _operation("export-sheets", "Export workbook sheets", "Create a separate CSV or TSV file for every worksheet.",
                   "Convert", [ext for ext in FAMILIES["sheet"] if ext not in ("csv", "tsv")], "multiple",
                   [{"key": "format", "label": "Sheet format", "type": "select", "default": "csv", "choices": ["csv", "tsv"]}],
                   "Includes hidden worksheets. Exports cached cell values where available, and formula text when stored results are missing."),
        _operation("pdf-to-office", "PDF to editable Office", "Rebuild PDF text and tables in Word, Excel, or PowerPoint.",
                   "Convert", ["pdf"], "target", [_target(["docx", "xlsx", "pptx"])],
                   "Uses selectable text and detected tables. Complex layouts can reflow. For scans, run OCR first or use PDF to slide images."),
        _operation("pdf-slides", "PDF to slide images", "Keep the appearance of each PDF page as a full-slide image.",
                   "Convert", ["pdf"], "pptx", note="Each slide contains one image. The slide size follows the first page."),
        _operation("merge-docx", "Combine Word documents", "Join two or more Word documents in the order shown.",
                   "Organize", ["docx"], "docx", note="Each document starts on a new page. The first document supplies the headers and footers.", multiple=True),
        _operation("extract-docx", "Extract Word content", "Save selected body paragraphs and tables to a new Word document.",
                   "Organize", ["docx"], "docx", [{"key": "ranges", "label": "Body items to keep", "type": "text", "placeholder": "1-3, 7, 10-12"}],
                   "Count paragraphs, tables, and other top-level body items from 1, including empty paragraphs. Items keep their original order. Headers, footers, and embedded resources stay with the document."),
        _operation("split-docx", "Split Word document", "Divide a Word document into files of a fixed number of body items.",
                   "Organize", ["docx"], "multiple", [{"key": "size", "label": "Body items per file", "type": "number", "default": "10"}],
                   "A paragraph or table counts as one body item. Headers, footers, and embedded resources stay with each file."),
        _operation("cut-office-pages", "Cut Office pages", "Save selected printed pages from an Office file as a PDF.",
                   "Organize", INPUTS, "pdf", [{"key": "ranges", "label": "Printed pages", "type": "text", "placeholder": "1-3, 7, 10-12"}],
                   "LibreOffice calculates the printed page layout. Enter the pages in the order you want."),
    ]


def find_soffice() -> str | None:
    candidates = [os.environ.get("SWISSPDF_SOFFICE"), shutil.which("soffice.com"), shutil.which("soffice")]
    for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        if base := os.environ.get(key):
            candidates += [str(Path(base) / "LibreOffice" / "program" / exe) for exe in ("soffice.com", "soffice.exe")]
    candidates.append("/Applications/LibreOffice.app/Contents/MacOS/soffice")
    return next((candidate for candidate in candidates if candidate and Path(candidate).is_file()), None)


def _libreoffice(src: Path, target: str, dest: Path, work: Path) -> Path:
    binary = find_soffice()
    if not binary:
        raise ValueError("This conversion needs LibreOffice. Install the free desktop suite, then retry.")
    ext = src.suffix[1:].lower()
    family = "draw" if ext in DRAW_INPUTS else FAMILY[ext]
    output_filter = PDF_FILTERS[family] if target == "pdf" else FILTERS[target]
    dest.mkdir(parents=True, exist_ok=True)
    profile = (work / "profile").resolve()
    command = [binary, f"-env:UserInstallation={profile.as_uri()}", "--headless", "--nologo",
               "--nodefault", "--nofirststartwizard", "--norestore", "--convert-to", f"{target}:{output_filter}",
               "--outdir", str(dest.resolve()), str(src.resolve())]
    # soffice launches a child process. A file-backed log keeps pipe handles in that
    # child from blocking timeout handling after its launcher exits.
    hidden = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    result = dest / f"{src.stem}.{target}"
    with tempfile.TemporaryFile() as log:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                   creationflags=hidden, start_new_session=os.name != "nt")
        try:
            process.wait(timeout=180)
        except subprocess.TimeoutExpired as exc:
            if os.name == "nt":
                taskkill = Path(os.environ["SystemRoot"]) / "System32" / "taskkill.exe"
                subprocess.run([str(taskkill), "/PID", str(process.pid), "/T", "/F"], capture_output=True, creationflags=hidden)
            else:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            if process.poll() is None:
                process.kill()
            process.wait()
            raise ValueError("LibreOffice took more than three minutes to convert this file.") from exc
        if process.returncode or not result.is_file() or not result.stat().st_size:
            log.seek(max(0, log.seek(0, os.SEEK_END) - 400))
            detail = log.read().decode(errors="replace").strip()
            raise ValueError(f"LibreOffice could not export {src.name} to {target.upper()}. Check whether it is damaged or password-protected."
                             + (f" ({detail})" if detail else ""))
    return result


@dataclass
class Table:
    rows: list[list] = field(default_factory=list)


@dataclass
class Section:
    title: str
    blocks: list[str | Table] = field(default_factory=list)


def _read_text(src: Path):
    data = src.read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252")


def _office_sections(src: Path, work: Path):
    ext = src.suffix[1:].lower()
    if ext == "txt":
        return [Section(src.stem, _read_text(src).splitlines())]
    if ext in ("csv", "tsv"):
        data = io.StringIO(_read_text(src), newline="")
        rows = list(csv.reader(data, delimiter="," if ext == "csv" else "\t"))
        return [Section(src.stem, [Table(rows)])]
    if ext not in CANONICAL.values():
        src = _libreoffice(src, CANONICAL[FAMILY[ext]], work / "normalized", work)
        ext = src.suffix[1:]
    if ext == "docx":
        from docx import Document
        from docx.table import Table as DocxTable

        blocks = []
        for item in Document(src).iter_inner_content():
            if isinstance(item, DocxTable):
                blocks.append(Table([[cell.text for cell in row.cells] for row in item.rows]))
            else:
                blocks.append(item.text)
        return [Section(src.stem, blocks)]
    if ext == "xlsx":
        from openpyxl import load_workbook

        book = load_workbook(src, read_only=True, data_only=False, keep_links=False)
        values = load_workbook(src, read_only=True, data_only=True, keep_links=False)
        try:
            sections = []
            for sheet in book.worksheets:
                rows = []
                for formulas, cached in zip(sheet.values, values[sheet.title].values):
                    row = [value if value is not None else formula for formula, value in zip(formulas, cached)]
                    while row and row[-1] is None:
                        row.pop()
                    rows.append(row)
                while rows and not rows[-1]:
                    rows.pop()
                sections.append(Section(sheet.title, [Table(rows)]))
            return sections
        finally:
            book.close()
            values.close()

    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    def slide_blocks(shapes):
        for shape in sorted(shapes, key=lambda item: (item.top or 0, item.left or 0)):
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                yield from slide_blocks(shape.shapes)
            elif shape.has_table:
                yield Table([[cell.text for cell in row.cells] for row in shape.table.rows])
            elif shape.has_text_frame and shape.text.strip():
                yield shape.text.replace("\v", "\n")

    return [Section(f"Slide {i}", list(slide_blocks(slide.shapes))) for i, slide in enumerate(Presentation(src).slides, 1)]


def _pdf_sections(src):
    import pymupdf

    sections = []
    with pymupdf.open(src) as pdf:
        if pdf.needs_pass:
            raise ValueError("Unlock this PDF before converting it.")
        for index, page in enumerate(pdf, 1):
            tables = page.find_tables().tables
            boxes = [pymupdf.Rect(table.bbox) for table in tables]
            content = [(box.y0, box.x0, Table(table.extract())) for box, table in zip(boxes, tables)]
            for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES, sort=True)["blocks"]:
                if block.get("type") != 0:
                    continue
                lines = []
                for line in block["lines"]:
                    words = []
                    for span in line["spans"]:
                        rect = pymupdf.Rect(span["bbox"])
                        center = (rect.top_left + rect.bottom_right) / 2
                        if not any(box.contains(center) for box in boxes):
                            words.append(span["text"])
                    if words:
                        lines.append("".join(words))
                if lines:
                    x, y = block["bbox"][:2]
                    content.append((y, x, "\n".join(lines)))
            if not content and (page.get_image_info() or page.get_drawings()):
                raise ValueError(f"Page {index} has graphics without selectable text. Run OCR first, or use PDF to slide images to preserve its appearance.")
            sections.append(Section(f"Page {index}", [item[2] for item in sorted(content, key=lambda item: item[:2])]))
    return sections


def _string(value):
    if value is None:
        return ""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(value))


def _write_docx(sections, output):
    from docx import Document

    doc = Document()
    for index, section in enumerate(sections):
        if index:
            doc.add_page_break()
        if len(sections) > 1:
            doc.add_heading(_string(section.title), level=1)
        for block in section.blocks:
            if isinstance(block, str):
                doc.add_paragraph(_string(block))
                continue
            width = max((len(row) for row in block.rows), default=0)
            for start in range(0, width, 8):
                columns = min(8, width - start)
                if width > 8:
                    doc.add_heading(f"Columns {start + 1}–{start + columns}", level=2)
                table = doc.add_table(rows=0, cols=columns)
                table.style = "Table Grid"
                for row in block.rows:
                    cells = table.add_row().cells
                    for cell, value in zip(cells, row[start:start + columns]):
                        cell.text = _string(value)
    doc.save(output)


def _write_xlsx(sections, output):
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell

    book = Workbook(write_only=True)
    for section in sections or [Section("Sheet")]:
        title = re.sub(r"[\\/*?:\[\]]", " ", _string(section.title))[:31].strip("' ") or "Sheet"
        name = title
        suffix = 2
        while name.casefold() in {s.casefold() for s in book.sheetnames}:
            tag = f" {suffix}"
            name = title[:31-len(tag)] + tag
            suffix += 1
        sheet = book.create_sheet(name)
        number = 0
        for block in section.blocks:
            for row in (block.rows if isinstance(block, Table) else [[block]]):
                number += 1
                if number > 1_048_576 or len(row) > 16384:
                    raise ValueError("The source exceeds the maximum dimensions of an Excel worksheet.")
                values = []
                for value in row:
                    if isinstance(value, str):
                        text = _string(value)
                        if len(text) > 32767:
                            raise ValueError("A text value exceeds Excel’s 32,767-character limit per cell.")
                        value = WriteOnlyCell(sheet, value=text)
                        value.data_type = "s"
                    values.append(value)
                sheet.append(values)
    book.save(output)


def _write_slides(sections, output):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
    def new_slide(title):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        frame = slide.shapes.add_textbox(Inches(.5), Inches(.3), Inches(12.3), Inches(.85)).text_frame
        frame.word_wrap = True
        p = frame.paragraphs[0]
        p.text, p.font.size, p.font.bold = _string(title), Pt(23), True
        p.font.color.rgb = RGBColor(32, 47, 62)
        return slide

    def add_lines(title, lines):
        for start in range(0, len(lines), 10):
            slide = new_slide(title)
            frame = slide.shapes.add_textbox(Inches(.6), Inches(1.35), Inches(12.15), Inches(5.8)).text_frame
            frame.word_wrap = True
            for index, line in enumerate(lines[start:start+10]):
                p = frame.add_paragraph() if index else frame.paragraphs[0]
                p.text, p.font.size, p.space_after = _string(line), Pt(17), Pt(6)

    for section in sections:
        pending = []
        if not section.blocks:
            new_slide(section.title)
        for block in section.blocks:
            if isinstance(block, str):
                for line in block.splitlines() or [""]:
                    pending.extend(textwrap.wrap(line, 74) or [""])
                continue
            add_lines(section.title, pending)
            pending = []
            width = max((len(row) for row in block.rows), default=0)
            if not width:
                new_slide(section.title)
            for col in range(0, width, 4):
                columns = min(4, width-col)
                for first in range(0, len(block.rows), 5):
                    rows = [row[col:col + columns] for row in block.rows[first:first+5]]
                    if any(len(_string(cell)) > 32 or "\n" in _string(cell) for row in rows for cell in row):
                        lines = [line for row in rows for line in textwrap.wrap("  |  ".join(_string(v) for v in row), 74)]
                        add_lines(section.title, lines)
                        continue
                    slide = new_slide(section.title)
                    table = slide.shapes.add_table(len(rows), columns, Inches(.6), Inches(1.4), Inches(12.1), Inches(.8*len(rows))).table
                    for y, row in enumerate(rows):
                        for x, value in enumerate(row):
                            cell = table.cell(y, x)
                            cell.text = _string(value)
                            cell.text_frame.paragraphs[0].font.size = Pt(15)
        add_lines(section.title, pending)
    if not len(deck.slides):
        new_slide("Document")
    deck.save(output)


def _write_flat(sections, output):
    ext = output.suffix.lower()
    if ext in (".csv", ".tsv") and len(sections) != 1:
        raise ValueError("CSV and TSV hold a single sheet. Export a single-sheet file, or choose XLSX to keep all sheets or pages.")
    with output.open("w", encoding="utf-8-sig" if ext in (".csv", ".tsv") else "utf-8", newline="") as stream:
        writer = csv.writer(stream, delimiter="," if ext == ".csv" else "\t")
        for index, section in enumerate(sections):
            if ext == ".txt" and len(sections) > 1:
                if index:
                    stream.write("\n")
                stream.write(f"{section.title}\n")
            for block in section.blocks:
                for row in (block.rows if isinstance(block, Table) else [[block]]):
                    if ext == ".txt":
                        stream.write("\t".join(_string(cell) for cell in row) + "\n")
                    else:
                        writer.writerow(row)


def _write_sections(sections, target, output, work):
    if target in ("csv", "tsv", "txt"):
        _write_flat(sections, output)
        return
    canonical = CANONICAL[FAMILY[target]]
    path = output if target == canonical else work / f"{output.stem}.{canonical}"
    {"docx": _write_docx, "xlsx": _write_xlsx, "pptx": _write_slides}[canonical](sections, path)
    if target != canonical:
        _libreoffice(path, target, output.parent, work)


def _convert(src, target, dest, work):
    ext = src.suffix[1:].lower()
    if ext not in FAMILY or target not in TARGETS or ext == target:
        raise ValueError("Choose a different, supported output format.")
    output = dest / f"{src.stem}.{target}"
    if ext in ("csv", "tsv", "txt"):
        sections = _office_sections(src, work)
        if target == "pdf":
            canonical = CANONICAL[FAMILY[ext]]
            intermediate = work / f"{src.stem}.{canonical}"
            _write_sections(sections, canonical, intermediate, work)
            return _libreoffice(intermediate, target, dest, work)
        _write_sections(sections, target, output, work)
    elif target == "pdf" or (target not in ("txt", "csv", "tsv") and FAMILY[ext] == FAMILY[target]):
        return _libreoffice(src, target, dest, work)
    else:
        sections = _office_sections(src, work)
        if all(not block.strip() if isinstance(block, str) else not any(_string(value).strip() for row in block.rows for value in row)
               for section in sections for block in section.blocks):
            raise ValueError("This file has no readable body text or table cells. Choose PDF to preserve its graphics and layout.")
        _write_sections(sections, target, output, work)
    return output


def _pages_as_slides(src, output):
    import pymupdf
    from pptx import Presentation
    from pptx.util import Inches

    deck = Presentation()
    with pymupdf.open(src) as pdf:
        if pdf.needs_pass or not len(pdf):
            raise ValueError("Open an unlocked PDF with at least one page.")
        first = pdf[0].rect
        ratio = min(10, max(.1, first.width / first.height))
        deck.slide_width = Inches(10 * min(1, ratio))
        deck.slide_height = Inches(10 * min(1, 1 / ratio))
        for page in pdf:
            slide = deck.slides.add_slide(deck.slide_layouts[6])
            scale = min(deck.slide_width / page.rect.width, deck.slide_height / page.rect.height)
            width, height = int(page.rect.width * scale), int(page.rect.height * scale)
            zoom = min(2, 2000 / max(page.rect.width, page.rect.height))
            image = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
            slide.shapes.add_picture(io.BytesIO(image.tobytes("png")), (deck.slide_width-width)//2,
                                     (deck.slide_height-height)//2, width, height)
    deck.save(output)


def _range_items(raw, count, label):
    items = []
    for token in str(raw or "").split(","):
        match = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", token)
        if not match:
            raise ValueError(f"Enter {label} like 1-3, 5.")
        start, end = int(match[1]), int(match[2] or match[1])
        if not 1 <= start <= end <= count:
            raise ValueError(f"This file has {count} {label}. Choose an ascending range between 1 and {count}.")
        items.extend(range(start - 1, end))
    return list(dict.fromkeys(items))


def _docx_body(document):
    from docx.oxml.ns import qn
    return [node for node in document.element.body if node.tag != qn("w:sectPr")]


def _cut_docx(src, dest, opts, op):
    from docx import Document

    document = Document(src)
    items = _docx_body(document)
    if not items:
        raise ValueError("This document has no body content to extract.")
    if op == "extract-docx":
        selections = [(_range_items(opts.get("ranges"), len(items), "body items"), "extract")]
    else:
        try:
            size = int(str(opts.get("size", 10)))
        except ValueError as exc:
            raise ValueError("Enter a positive whole number of body items per file.") from exc
        if size <= 0:
            raise ValueError("Enter a positive whole number of body items per file.")
        if (len(items) + size - 1) // size > 500:
            raise ValueError("Choose a larger group size to create at most 500 files at once.")
        selections = [(range(i, min(i + size, len(items))), f"part-{i//size+1:03d}") for i in range(0, len(items), size)]
    body = document.element.body
    section_properties = body.sectPr
    for item in items:
        body.remove(item)
    outputs = []
    for indexes, suffix in selections:
        selected = [items[i] for i in sorted(indexes)]
        for item in selected:
            if section_properties is None:
                body.append(item)
            else:
                section_properties.addprevious(item)
        path = dest / f"{src.stem}-{suffix}.docx"
        document.save(path)
        outputs.append(path)
        for item in selected:
            body.remove(item)
    return outputs


def run(op: str, files: list[Path], opts: dict, dest: Path) -> list[Path]:
    metadata = next((tool for tool in operations() if tool["id"] == op), None)
    if metadata is None:
        raise ValueError("Unknown Office operation.")
    if op == "merge-docx":
        if len(files) < 2:
            raise ValueError("Choose at least two Word documents.")
    elif not files or (op != "convert-office" and len(files) != 1):
        raise ValueError("Choose one file for this tool.")
    if any(file.suffix[1:].lower() not in metadata["inputs"] for file in files):
        raise ValueError("Choose a supported input format for this tool.")
    src = files[0]
    dest.mkdir(parents=True, exist_ok=True)
    if op == "merge-docx":
        from docx import Document
        from docxcompose.composer import Composer

        master = Document(src)
        composer = Composer(master)
        for file in files[1:]:
            master.add_page_break()
            composer.append(Document(file))
        output = dest / f"{src.stem}-combined.docx"
        composer.save(output)
        return [output]
    if op in ("extract-docx", "split-docx"):
        return _cut_docx(src, dest, opts, op)
    if op == "pdf-slides":
        output = dest / f"{src.stem}-slides.pptx"
        _pages_as_slides(src, output)
        return [output]
    with tempfile.TemporaryDirectory(prefix="swisspdf-office-") as tmp:
        work = Path(tmp)
        target = str(opts.get("target", "")).lower()
        if op == "convert-drawing":
            target = target or "pdf"
            if target not in metadata["targetsByInput"][src.suffix[1:].lower()]:
                raise ValueError("Choose a supported drawing output format.")
            return [_libreoffice(src, target, dest, work)]
        if op == "export-sheets":
            extension = opts.get("format", "csv")
            if extension not in ("csv", "tsv"):
                raise ValueError("Choose CSV or TSV for worksheet exports.")
            outputs = []
            for index, section in enumerate(_office_sections(src, work), 1):
                name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", section.title).strip(" .") or "Sheet"
                path = dest / f"{index:02d}-{name}.{extension}"
                _write_flat([section], path)
                outputs.append(path)
            return outputs
        if op == "convert-office":
            target = target or "pdf"
            if any(target not in metadata["targetsByInput"][file.suffix[1:].lower()] for file in files):
                raise ValueError("Choose an output format available for all selected files.")
            if len(files) == 1:
                return [_convert(src, target, dest, work)]
            outputs = []
            for index, file in enumerate(files):
                item = work / str(index)
                outbox = item / "output"
                outbox.mkdir(parents=True)
                try:
                    rendered = _convert(file, target, outbox, item)
                except Exception as error:
                    raise ValueError(f"{file.name}: {error}") from error
                output = dest / rendered.name
                number = 2
                while output.exists():
                    output = dest / f"{rendered.stem} ({number}){rendered.suffix}"
                    number += 1
                shutil.move(rendered, output)
                outputs.append(output)
            return outputs
        if op == "pdf-to-office":
            target = target or "docx"
            if target not in ("docx", "xlsx", "pptx"):
                raise ValueError("Choose DOCX, XLSX, or PPTX for an editable PDF export.")
            output = dest / f"{src.stem}.{target}"
            _write_sections(_pdf_sections(src), target, output, work)
            return [output]
        import pymupdf
        rendered = _convert(src, "pdf", work / "render", work)
        output = dest / f"{src.stem}-pages.pdf"
        with pymupdf.open(rendered) as pdf:
            pdf.select(_range_items(opts.get("ranges"), len(pdf), "printed pages"))
            pdf.save(output, garbage=4, deflate=True)
        return [output]

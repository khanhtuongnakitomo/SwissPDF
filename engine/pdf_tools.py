"""Local PDF and image operations for the SwissPDF desktop application."""

from __future__ import annotations

import base64
import html
import io
import math
import os
import re
import shutil
from pathlib import Path

import pymupdf as pdf
from PIL import Image, ImageOps


IMAGES = ["png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff", "gif"]
POSITIONS = ["Top left", "Top center", "Top right", "Center", "Bottom left", "Bottom center", "Bottom right"]
MAX_PIXELS = 40_000_000


def field(key, label, kind="text", **rest):
    return dict(key=key, label=label, type=kind, **rest)


def select(key, label, choices):
    return field(key, label, "select", choices=choices, default=choices[0])


def operation(op, title, description, category, options=(), *, inputs=None, multiple=False, output="pdf", **extra):
    return dict(id=op, title=title, description=description, category=category,
                inputs=inputs or ["pdf"], multiple=multiple, output=output, options=list(options), **extra)


def tessdata_dir():
    candidates = [os.environ.get("SWISSPDF_TESSDATA"), Path(__file__).parent / "tessdata",
                  os.environ.get("TESSDATA_PREFIX")]
    return next((Path(p) for p in candidates if p and (Path(p) / "eng.traineddata").is_file()), None)


def operations():
    optional_pages = field("pages", "Pages", placeholder="All pages, or e.g. 1, 3-5")
    required_pages = field("pages", "Pages", placeholder="e.g. 1, 3-5")
    target_image = select("target", "Image format", ["png", "jpg", "webp", "tiff", "bmp"])
    term = field("find", "Text to find", placeholder="Enter text from one line")
    text_value = field("text", "Text", placeholder="Type your text")
    tools = [
        operation("pdf-merge", "Merge PDFs", "Combine PDF files in the order you choose.", "Organize",
                  multiple=True, minFiles=2),
        operation("pdf-extract", "Extract pages", "Save a selection of pages as a new PDF.", "Organize", [required_pages]),
        operation("pdf-reorder", "Reorder pages", "Arrange pages in a new sequence. Pages may repeat.", "Organize",
                  [field("pages", "New page sequence", placeholder="e.g. 3, 1-2, 4")],
                  note="Only the listed pages appear in the result. Use a descending range to reverse a section."),
        operation("pdf-delete", "Remove pages", "Drop selected pages from a copy of a PDF.", "Organize", [required_pages]),
        operation("pdf-split", "Split PDF", "Divide a document into files of a fixed page count.", "Organize",
                  [field("size", "Pages per file", "number", default="1")], output="multiple"),
        operation("pdf-rotate", "Rotate pages", "Turn all pages or a selected range.", "Organize",
                  [select("angle", "Clockwise rotation", ["90", "180", "270"]), optional_pages]),
        operation("images-to-pdf", "Images to PDF", "Collect pictures into a PDF in your chosen order.", "Convert",
                  [select("paper", "Page size", ["Fit to image", "A4", "US Letter"])], inputs=IMAGES, multiple=True,
                  note="Each image or animation frame becomes a page. Transparent areas print white."),
        operation("pdf-to-images", "PDF to images", "Export a separate image for each selected page.", "Convert",
                  [target_image, select("dpi", "Resolution (DPI)", ["150", "72", "200", "300"]), optional_pages],
                  output="multiple"),
        operation("image-convert", "Convert image", "Save a picture in another image format.", "Convert",
                  [target_image], inputs=IMAGES, output="target",
                  note="A still image uses the first frame of an animated or multipage source."),
        operation("pdf-replace", "Replace PDF text", "Find a phrase and replace it on selected pages.", "Edit",
                  [term, field("replacement", "Replacement text"), optional_pages],
                  note="Works on selectable text on one line. New text uses a fitted sans-serif font in the original space."),
        operation("pdf-redact", "Redact text", "Permanently black out matching text on selected pages.", "Edit",
                  [term, optional_pages],
                  note="Searches selectable text on one line. The result is flattened to page images and loses text selection, links, forms, and attachments."),
        operation("pdf-redact-area", "Redact an area", "Permanently cover a rectangular area of a page.", "Edit",
                  [optional_pages, field("left", "Left edge (% from left)", "number", default="10"),
                   field("top", "Top edge (% from top)", "number", default="10"),
                   field("right", "Right edge (% from left)", "number", default="50"),
                   field("bottom", "Bottom edge (% from top)", "number", default="25")],
                  note="Coordinates refer to the visible page. The flattened result contains page images only."),
        operation("pdf-add-text", "Add PDF text", "Place a line of text on selected pages.", "Edit",
                  [text_value, select("position", "Position", POSITIONS + ["Custom point"]),
                   field("x", "Custom left edge (%)", "number", default="10"),
                   field("y", "Custom top edge (%)", "number", default="10"),
                   field("size", "Font size (pt)", "number", default="16"), optional_pages]),
        operation("pdf-watermark", "Watermark PDF", "Apply a translucent text stamp to selected pages.", "Edit",
                  [text_value, optional_pages]),
        operation("pdf-number", "Number pages", "Print page numbers in the footer.", "Edit",
                  [field("start", "First number", "number", default="1"),
                   select("position", "Position", ["Bottom center", "Bottom left", "Bottom right"])]),
        operation("pdf-compress", "Compress PDF", "Optimize a PDF for storage or sharing.", "Edit",
                  [select("mode", "Compression", ["Lossless", "Downsample images"])],
                  note="Downsampling lowers high-resolution images to 150 DPI. If optimization cannot save space, the result keeps the original bytes."),
        operation("pdf-protect", "Protect PDF", "Require a password to open an AES-256 encrypted PDF.", "Edit",
                  [field("password", "New password", "password")]),
        operation("pdf-unlock", "Unlock PDF", "Save an unencrypted copy with the current password.", "Edit",
                  [field("password", "Current password", "password")]),
    ]
    if tessdata_dir():
        tools.append(operation("pdf-ocr", "Make scans searchable", "Add searchable English text to scanned PDF pages.", "Convert",
                               [select("mode", "Pages to recognize", ["Pages without text", "Every page"])],
                               note="Recognized pages are rendered at 200 DPI. OCR accuracy depends on scan quality."))
    return tools


def page_selection(value, total, *, required=False):
    raw = str(value or "").strip()
    if not raw:
        if required:
            raise ValueError("Enter at least one page number.")
        return list(range(total))
    selected = []
    for item in raw.split(","):
        match = re.fullmatch(r"\s*(\d+)\s*(?:[-–]\s*(\d+)\s*)?", item)
        if not match:
            raise ValueError("Use page numbers or ranges, such as 1, 3-5.")
        first, last = int(match[1]), int(match[2] or match[1])
        if not (1 <= first <= total and 1 <= last <= total):
            raise ValueError(f"Page numbers must be between 1 and {total}.")
        step = 1 if last >= first else -1
        if len(selected) + abs(last - first) + 1 > max(100000, total):
            raise ValueError("This page sequence is too long.")
        selected.extend(range(first - 1, last - 1 + step, step))
    return selected


def integer(opts, key, default, low, high):
    try:
        value = int(str(opts.get(key, default)))
        if low <= value <= high:
            return value
    except (ValueError, TypeError):
        pass
    raise ValueError(f"Enter a whole number between {low} and {high} for {key}.")


def choose(opts, key, allowed):
    value = opts.get(key, allowed[0])
    if value not in allowed:
        raise ValueError(f"Choose a supported {key}.")
    return value


def open_pdf(path):
    doc = pdf.open(path)
    if not doc.is_pdf or doc.needs_pass or not doc.page_count:
        doc.close()
        raise ValueError("Choose a nonempty PDF. Open password-protected files with Unlock PDF first.")
    return doc


def save(doc, path, **kwargs):
    doc.save(path, garbage=4, deflate=True, use_objstms=1, **kwargs)
    return [path]


def checked_render(page, dpi):
    w, h = page.rect.width, page.rect.height
    if w <= 0 or h <= 0 or math.ceil(w*dpi/72) * math.ceil(h*dpi/72) > MAX_PIXELS:
        raise ValueError("This page is too large to render at the selected resolution.")
    return page.get_pixmap(dpi=dpi, colorspace=pdf.csRGB, alpha=False)


def checked_image(image):
    if image.width * image.height > MAX_PIXELS:
        raise ValueError("Images must be at most 40 megapixels.")
    return ImageOps.exif_transpose(image)


def rgb_white(image):
    if "A" in image.getbands() or "transparency" in image.info:
        rgba = image.convert("RGBA")
        white = Image.new("RGB", rgba.size, "white")
        white.paste(rgba, mask=rgba.getchannel("A"))
        return white
    return image.convert("RGB")


def image_bytes(image, fmt="PNG"):
    buffer = io.BytesIO()
    image.save(buffer, format=fmt)
    return buffer.getvalue()


def convert_image(files, opts, dest):
    target = choose(opts, "target", ["png", "jpg", "webp", "tiff", "bmp"])
    out = dest / f"{files[0].stem}-converted.{target}"
    with Image.open(files[0]) as source:
        image = checked_image(source)
        if target in ["jpg", "bmp"]:
            image = rgb_white(image)
        elif image.mode not in ["L", "RGB", "RGBA"]:
            image = image.convert("RGBA")
        image.save(out)
    return [out]


def images_to_pdf(files, opts, dest):
    paper = choose(opts, "paper", ["Fit to image", "A4", "US Letter"])
    with pdf.open() as doc:
        for file in files:
            with Image.open(file) as source:
                for frame in range(getattr(source, "n_frames", 1)):
                    source.seek(frame)
                    image = rgb_white(checked_image(source))
                    if paper == "Fit to image":
                        # Use 96 DPI for screen images and respect a source's physical scale.
                        density = source.info.get("dpi", (96, 96))[0]
                        dpi = density if isinstance(density, (int, float)) and 10 <= density <= 2400 else 96
                        width, height = image.width*72/dpi, image.height*72/dpi
                        factor = min(1, 14400 / max(width, height))
                        width, height = max(1, width*factor), max(1, height*factor)
                    else:
                        width, height = (595.28, 841.89) if paper == "A4" else (612, 792)
                        if image.width > image.height:
                            width, height = height, width
                    page = doc.new_page(width=width, height=height)
                    # Reuse a JPEG stream when it already has the correct orientation and color space.
                    if source.format == "JPEG" and source.getexif().get(274, 1) == 1 and source.mode in ("L", "RGB"):
                        page.insert_image(page.rect, filename=str(file), keep_proportion=True)
                    else:
                        page.insert_image(page.rect, stream=image_bytes(image), keep_proportion=True)
        return save(doc, dest / f"{files[0].stem}-images.pdf")


def export_images(doc, stem, opts, dest):
    target = choose(opts, "target", ["png", "jpg", "webp", "tiff", "bmp"])
    dpi = int(choose(opts, "dpi", ["150", "72", "200", "300"]))
    outputs = []
    for seq, index in enumerate(page_selection(opts.get("pages"), len(doc)), start=1):
        pix = checked_render(doc[index], dpi)
        path = dest / f"{stem}-{seq:03d}-page-{index+1}.{target}"
        if target in ["png", "jpg"]:
            pix.save(path)
        else:
            with Image.frombytes("RGB", (pix.width, pix.height), pix.samples) as image:
                image.save(path, dpi=(dpi, dpi))
        outputs.append(path)
    return outputs


def merge_pdfs(files, dest):
    bookmarks = []
    with pdf.open() as merged:
        for file in files:
            with open_pdf(file) as source:
                start = len(merged)
                merged.insert_pdf(source)
                for level, title, page in source.get_toc():
                    if page >= 1:
                        bookmarks.append((level, title, page + start))
                    else:
                        # Preserve hierarchy for entries with external or missing destinations.
                        bookmarks.append((level, title, -1))
        if bookmarks:
            merged.set_toc(bookmarks)
        return save(merged, dest / f"{files[0].stem}-merged.pdf")


def split_pdf(doc, stem, opts, dest):
    size = integer(opts, "size", 1, 1, 1_000_000)
    outputs = []
    for first in range(0, len(doc), size):
        last = min(first + size, len(doc)) - 1
        with pdf.open() as piece:
            piece.insert_pdf(doc, from_page=first, to_page=last)
            outputs += save(piece, dest / f"{stem}-pages-{first+1:03d}-{last+1:03d}.pdf")
    return outputs


def matches(page, term):
    pattern = re.compile(re.escape(term), re.IGNORECASE)
    flags = pdf.TEXTFLAGS_RAWDICT & ~pdf.TEXT_PRESERVE_IMAGES
    for block in page.get_text("rawdict", flags=flags)["blocks"]:
        for line in block.get("lines", []):
            chars = [c for span in line["spans"] for c in span["chars"]]
            line_text = "".join(c["c"] for c in chars)
            for found in pattern.finditer(line_text):
                area = pdf.Rect()
                for char in chars[found.start():found.end()]:
                    area |= pdf.Rect(char["bbox"])
                if not area.is_empty:
                    yield area, line["dir"]


def write_html(page, rect, content, size, *, align="left", rotation=0, opacity=1):
    css = (f"body {{font-family:sans-serif; font-size:{size}pt; margin:0; padding:0; "
           f"line-height:1; text-align:{align}; }}")
    spare, _ = page.insert_htmlbox(rect, html.escape(content).replace("\n", "<br>"), css=css,
                                   scale_low=0, rotate=rotation, opacity=opacity)
    if spare < 0:
        raise ValueError("The new text does not fit in the available space.")


def redaction_rect(page, opts):
    defaults = {"left": 10, "top": 10, "right": 50, "bottom": 25}
    x1, y1, x2, y2 = [integer(opts, k, v, 0, 100) for k, v in defaults.items()]
    if x1 >= x2 or y1 >= y2:
        raise ValueError("The right and bottom edges must be beyond the left and top edges.")
    w, h = page.rect.width / 100, page.rect.height / 100
    return pdf.Rect(x1*w, y1*h, x2*w, y2*h) * page.derotation_matrix


def change_text(doc, op, opts):
    term = str(opts.get("find", ""))
    if op != "pdf-redact-area" and not term.strip():
        raise ValueError("Enter the text to find.")
    replacement = str(opts.get("replacement", ""))
    count = 0
    for index in dict.fromkeys(page_selection(opts.get("pages"), len(doc))):
        page = doc[index]
        hits = ([(redaction_rect(page, opts), (1, 0))] if op == "pdf-redact-area"
                else list(matches(page, term)))
        if not hits:
            continue
        for rect, _ in hits:
            fill = (1, 1, 1) if op == "pdf-replace" else (0, 0, 0)
            page.add_redact_annot(rect, fill=fill, cross_out=False)
        page.apply_redactions(graphics=0, images=0 if op == "pdf-replace" else 2)
        if op == "pdf-replace" and replacement:
            for rect, direction in hits:
                angle = math.degrees(math.atan2(-direction[1], direction[0])) % 360
                rotation = int(round(angle / 90) * 90) % 360
                height = rect.width if rotation in (90, 270) else rect.height
                write_html(page, rect, replacement, max(1, height * 0.78), rotation=rotation)
        count += len(hits)
    if not count:
        raise ValueError("No matching text on those pages. For a scan, use Redact an area or run OCR first.")


def flatten_redacted(doc, out):
    # Reconstruct the entire file from its rendered pages. Original content streams,
    # shared images, comments, metadata, and embedded files cannot carry hidden copies.
    with pdf.open() as result:
        for page in doc:
            pix = checked_render(page, 150)
            new_page = result.new_page(width=page.rect.width, height=page.rect.height)
            new_page.insert_image(new_page.rect, pixmap=pix, keep_proportion=False)
        return save(result, out)


def stamp_pages(doc, op, opts):
    number = op == "pdf-number"
    watermark = op == "pdf-watermark"
    content = str(opts.get("text", ""))
    if not number and not content.strip():
        raise ValueError("Enter the text to place on the page.")
    positions = ["Bottom center", "Bottom left", "Bottom right"] if number else POSITIONS + ["Custom point"]
    position = "Center" if watermark else choose(opts, "position", positions)
    size = 42 if watermark else (11 if number else integer(opts, "size", 16, 1, 144))
    first = integer(opts, "start", 1, 0, 99_999_999) if number else 1
    for index in dict.fromkeys(page_selection(opts.get("pages"), len(doc))):
        page = doc[index]
        w, h = page.rect.width, page.rect.height
        margin = min(24, w * .05, h * .05)
        block = min(h - margin*2, size*1.8)
        top = (margin if position.startswith("Top") else
               h - margin - block if position.startswith("Bottom") else (h - block)/2)
        area = pdf.Rect(margin, top, w-margin, top+block) * page.derotation_matrix
        align = position.split()[-1].lower()
        if position == "Custom point":
            x = w * integer(opts, "x", 10, 0, 99) / 100
            y = h * integer(opts, "y", 10, 0, 99) / 100
            area = pdf.Rect(x, y, w, min(h, y + block)) * page.derotation_matrix
            align = "left"
        write_html(page, area, str(first + index) if number else content, size,
                   align=align, rotation=page.rotation, opacity=.35 if watermark else 1)


def searchable_copy(doc, opts, dest):
    data = tessdata_dir()
    if data is None:
        raise ValueError("English OCR language data is unavailable.")
    mode = choose(opts, "mode", ["Pages without text", "Every page"])
    with pdf.open() as result:
        for index, page in enumerate(doc):
            if mode == "Pages without text" and page.get_text().strip():
                result.insert_pdf(doc, from_page=index, to_page=index)
                continue
            pix = checked_render(page, 200)
            data_bytes = pix.pdfocr_tobytes(language="eng", tessdata=str(data))
            with pdf.open("pdf", data_bytes) as recognized:
                result.insert_pdf(recognized)
        return save(result, dest)


def password_copy(path, dest, op, opts):
    password = str(opts.get("password", ""))
    if not password or len(password) > 40:
        raise ValueError("Enter a password of 1 to 40 characters.")
    if op == "pdf-protect":
        with open_pdf(path) as doc:
            return save(doc, dest, encryption=pdf.PDF_ENCRYPT_AES_256, user_pw=password, owner_pw=password)
    with pdf.open(path) as doc:
        if not doc.is_pdf:
            raise ValueError("Choose a protected PDF.")
        if not doc.needs_pass and not doc.metadata.get("encryption"):
            raise ValueError("This PDF is already unlocked.")
        if not doc.authenticate(password):
            raise ValueError("The current password is incorrect.")
        return save(doc, dest, encryption=pdf.PDF_ENCRYPT_NONE)


def run(op: str, files: list[Path], opts: dict, dest: Path) -> list[Path]:
    specs = {s["id"]: s for s in operations()}
    spec = specs.get(op)
    if spec is None:
        raise ValueError("Unknown PDF or image tool.")
    if len(files) < spec.get("minFiles", 1) or (not spec["multiple"] and len(files) != 1):
        raise ValueError("Choose the required number of input files.")
    if any(p.suffix.lower().lstrip(".") not in spec["inputs"] for p in files):
        raise ValueError("Choose a supported file type.")
    source = files[0]
    out = dest / f"{source.stem}-{op.removeprefix('pdf-')}.pdf"
    if op == "pdf-merge":
        return merge_pdfs(files, dest)
    if op == "images-to-pdf":
        return images_to_pdf(files, opts, dest)
    if op == "image-convert":
        return convert_image(files, opts, dest)
    if op in ("pdf-protect", "pdf-unlock"):
        return password_copy(source, out, op, opts)
    with open_pdf(source) as doc:
        if op == "pdf-to-images":
            return export_images(doc, source.stem, opts, dest)
        if op == "pdf-split":
            return split_pdf(doc, source.stem, opts, dest)
        if op == "pdf-ocr":
            return searchable_copy(doc, opts, out)
        if op in ("pdf-extract", "pdf-reorder", "pdf-delete"):
            pages = page_selection(opts.get("pages"), len(doc), required=True)
            if op == "pdf-delete":
                removed = set(pages)
                pages = [n for n in range(len(doc)) if n not in removed]
                if not pages:
                    raise ValueError("Keep at least one page in the document.")
            doc.select(pages)
        elif op == "pdf-rotate":
            angle = int(choose(opts, "angle", ["90", "180", "270"]))
            for index in dict.fromkeys(page_selection(opts.get("pages"), len(doc))):
                page = doc[index]
                page.set_rotation((page.rotation + angle) % 360)
        elif op in ("pdf-replace", "pdf-redact", "pdf-redact-area"):
            change_text(doc, op, opts)
            if op != "pdf-replace":
                return flatten_redacted(doc, out)
        elif op in ("pdf-number", "pdf-add-text", "pdf-watermark"):
            stamp_pages(doc, op, opts)
        elif op == "pdf-compress":
            if choose(opts, "mode", ["Lossless", "Downsample images"]) == "Downsample images":
                doc.rewrite_images(dpi_threshold=200, dpi_target=150, quality=80, bitonal=False)
            save(doc, out)
            if out.stat().st_size >= source.stat().st_size:
                shutil.copyfile(source, out)
            return [out]
        return save(doc, out)


def preview(file: Path, page: int) -> dict:
    if file.suffix.lower() == ".pdf":
        with open_pdf(file) as doc:
            if not 1 <= page <= len(doc):
                raise ValueError(f"Choose a page from 1 to {len(doc)}.")
            sheet = doc[page-1]
            w, h = sheet.rect.width, sheet.rect.height
            scale = min(2, 1024 / max(w, h))
            thumb = sheet.get_pixmap(matrix=pdf.Matrix(scale, scale), colorspace=pdf.csRGB, alpha=False)
            data, count = thumb.tobytes("jpg", jpg_quality=82), len(doc)
    elif file.suffix.lower().lstrip(".") in IMAGES:
        with Image.open(file) as source:
            count = getattr(source, "n_frames", 1)
            if not 1 <= page <= count:
                raise ValueError(f"Choose a frame from 1 to {count}.")
            source.seek(page-1)
            image = rgb_white(checked_image(source))
            w, h = image.size
            image.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
            data = image_bytes(image, "JPEG")
    else:
        raise ValueError("Preview is available for PDF and image files.")
    return dict(dataUrl="data:image/jpeg;base64," + base64.b64encode(data).decode("ascii"),
                pages=count, width=w, height=h)

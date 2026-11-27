"""Extract Office document parts while keeping native package content editable."""

from __future__ import annotations

import posixpath
import re
import shutil
from copy import deepcopy
from pathlib import Path
from urllib.parse import unquote
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree


REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
RID = f"{{{REL}}}id"
PPT = "http://schemas.openxmlformats.org/presentationml/2006/main"
XLS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def operations():
    ranges = lambda name: {"key":"ranges", "label":name, "type":"text", "placeholder":"e.g. 1-3, 5"}
    size = {"key":"size", "label":"Slides per file", "type":"number", "default":"1"}
    specs = [
        ("pptx-extract", "Extract slides", "Save selected PowerPoint slides in a new presentation.", "pptx", [ranges("Slide numbers")]),
        ("pptx-reorder", "Reorder slides", "Set the slide order of a PowerPoint presentation.", "pptx", [ranges("All slides in their new order")]),
        ("pptx-split", "Split presentation", "Divide a presentation into smaller PowerPoint files.", "multiple", [size]),
        ("xlsx-extract", "Extract worksheets", "Save selected Excel sheets together in their own workbook.", "xlsx", [ranges("Sheet numbers (include hidden tabs in the count)")]),
        ("xlsx-split", "Split workbook", "Create one workbook per visible worksheet.", "multiple", []),
        ("xlsx-merge-values", "Combine workbook values", "Collect visible worksheets from several workbooks as values.", "xlsx", []),
    ]
    result = []
    for op, title, description, output, options in specs:
        ext = op.split("-")[0]
        multiple = op == "xlsx-merge-values"
        note = ("Slide layouts, media, and speaker notes travel with selected slides. Links to omitted slides require keeping their destinations."
                if ext == "pptx" else
                "Keeps formulas, charts, and formatting. Keep related sheets together. Shared caches may include data from omitted tabs. Macro-enabled files require conversion to XLSX first.")
        if op == "xlsx-split":
            note = "Hidden sheets are skipped. Visible sheets must be independent. Use Extract worksheets to keep dependent tabs together."
        if multiple:
            note = "Copies visible sheets as values. Formulas use saved results. Formatting, charts, macros, and hidden sheets are omitted. Duplicate tab names receive a suffix."
        result.append(dict(id=op, title=title, description=description, category="Organize",
                           inputs=[ext], multiple=multiple, minFiles=2 if multiple else 1,
                           options=options, output=output, note=note))
    return result


def xml(data):
    return etree.fromstring(data, parser=etree.XMLParser(resolve_entities=False, no_network=True))


def encoded(tree):
    return etree.tostring(tree, encoding="UTF-8", xml_declaration=True, standalone=True)


def relations(part):
    folder, name = posixpath.split(part)
    return posixpath.join(folder, "_rels", name + ".rels")


def resolve(part, target):
    path = unquote(target.split("#")[0])
    return posixpath.normpath(posixpath.join(posixpath.dirname(part), path)).lstrip("/")


def tag(element):
    return etree.QName(element).localname


def sheet_dependencies(expression, names, omitted, tables):
    # Excel double-quoted strings are literal text. An INDIRECT expression can
    # construct references dynamically, so a partial workbook cannot verify it.
    expression = re.sub(r'"(?:[^"]|"")*"', "", expression)
    if re.search(r"\bINDIRECT\s*\(", expression, re.I):
        raise ValueError("A retained formula uses INDIRECT. Keep all sheets together or replace that formula with its value first.")
    for match in re.finditer(r"(?:'((?:[^']|'')+)'|([\w.]+(?::[\w.]+)?))!", expression):
        ref = (match[1] or match[2]).replace("''", "'").casefold()
        if "[" in ref:
            continue  # An explicitly external workbook is still external in its copy.
        edges = ref.split(":", 1)
        deps = set(edges)
        if len(edges) == 2 and all(name in names for name in edges):
            lo, hi = sorted(names.index(name) for name in edges)
            deps.update(names[lo:hi+1])
        if deps & omitted:
            raise ValueError(f"A retained formula or chart refers to an omitted sheet ({match.group(0)[:-1]}). Keep the referenced sheets together.")
    for table in tables:
        if re.search(r"(?<![\w.])" + re.escape(table) + r"(?![\w.])", expression, re.I):
            raise ValueError(f"A retained formula refers to table {table} on an omitted sheet. Keep that sheet with the formula.")


def verify_sheet_parts(package, kept, changes, items, indices):
    omitted = {s.get("name").casefold() for i, s in enumerate(items) if i not in indices}
    if not omitted:
        return
    names = [s.get("name").casefold() for s in items]
    orphan_tables = []
    for part in package.namelist():
        if part not in kept and part.startswith("xl/tables/") and part.endswith(".xml"):
            table = xml(package.read(part))
            orphan_tables.extend(t for t in (table.get("name"), table.get("displayName")) if t)
    tags = {"f", "formula", "formula1", "formula2", "definedName", "calculatedColumnFormula", "totalsRowFormula"}
    from io import BytesIO
    for part in kept:
        if not part.startswith("xl/") or not part.endswith(".xml") or part in ("xl/styles.xml", "xl/sharedStrings.xml"):
            continue
        stream = BytesIO(changes[part]) if part in changes else package.open(part)
        with stream:
            for _, element in etree.iterparse(stream, events=("end",), resolve_entities=False, no_network=True):
                name = tag(element)
                if name in tags and element.text:
                    sheet_dependencies(element.text, names, omitted, orphan_tables)
                if name == "worksheetSource" and element.get("sheet", "").casefold() in omitted:
                    raise ValueError("A pivot table uses an omitted sheet. Keep the pivot's source with it.")
                if name == "hyperlink" and element.get("location"):
                    sheet_dependencies(element.get("location"), names, omitted, orphan_tables)
                element.clear()
                while element.getprevious() is not None:
                    del element.getparent()[0]


def check_package(package):
    types = xml(package.read("[Content_Types].xml"))
    if any("macroenabled" in n.get("ContentType", "").lower() or "vba" in n.get("ContentType", "").lower() for n in types):
        raise ValueError("Use the Office converter to save a macro-free copy first.")
    if any(part.lower().startswith("_xmlsignatures/") for part in package.namelist()):
        raise ValueError("This document is digitally signed. Save an unsigned working copy in its editor first.")


def strip_presentation_refs(tree, omitted_rels, kept_numbers, reordered):
    for child in tree.findall(f".//{{{PPT}}}custShow"):
        for slide in child.findall(f".//{{{PPT}}}sld"):
            if slide.get(RID) in omitted_rels:
                slide.getparent().remove(slide)
        if not child.findall(f".//{{{PPT}}}sld"):
            child.getparent().remove(child)
    for node in tree.xpath(".//*[local-name()='sectionLst']"):
        if reordered:
            raise ValueError("This presentation groups slides into named sections. Reorder slides in the presentation editor to keep the section boundaries.")
        for section in list(node):
            slides = section.xpath(".//*[local-name()='sldId']")
            for slide in slides:
                if slide.get("id") not in kept_numbers:
                    slide.getparent().remove(slide)
            if not section.xpath(".//*[local-name()='sldId']"):
                node.remove(section)


def workbook_views(tree, items, indices):
    visible = [i for i in indices if items[i].get("state", "visible") == "visible"]
    if not visible:
        raise ValueError("An Excel workbook needs at least one visible sheet. Include a visible tab in the selection.")
    for view in tree.findall(f".//{{{XLS}}}workbookView"):
        old_index = int(view.get("activeTab", 0))
        view.set("activeTab", str(indices.index(old_index if old_index in visible else visible[0])))
        view.set("firstSheet", "0")
    for name in tree.findall(f".//{{{XLS}}}definedName"):
        if name.get("localSheetId") is None:
            continue
        old_index = int(name.get("localSheetId"))
        if old_index in indices:
            name.set("localSheetId", str(indices.index(old_index)))
        else:
            name.getparent().remove(name)
    for calc in tree.findall(f".//{{{XLS}}}calcPr"):
        calc.set("fullCalcOnLoad", "1")


def reachable(package, changes, excluded):
    parts = set(package.namelist())
    keep, pending = {"[Content_Types].xml"}, [""]
    while pending:
        parent = pending.pop()
        relname = relations(parent)
        if relname not in parts:
            continue
        keep.add(relname)
        reltree = xml(changes[relname] if relname in changes else package.read(relname))
        for edge in list(reltree):
            if edge.get("TargetMode") == "External":
                continue
            target = resolve(parent, edge.get("Target"))
            if target in excluded:
                if parent == "ppt/viewProps.xml":
                    # Drop only the cached outline view state for omitted slides.
                    view = xml(changes[parent] if parent in changes else package.read(parent))
                    for node in view.iter():
                        if node.get(RID) == edge.get("Id"):
                            node.getparent().remove(node)
                    changes[parent] = encoded(view)
                    reltree.remove(edge)
                    continue
                raise ValueError("A retained part links to an omitted slide or sheet. Include the destination or remove that link in the editor first.")
            if edge.get("Type", "").endswith("/thumbnail") and not parent:
                reltree.remove(edge)
                continue
            if target not in parts:
                raise ValueError("An internal document link is missing. Open and resave the file in its editor before retrying.")
            if target not in keep:
                keep.add(target)
                pending.append(target)
        changes[relname] = encoded(reltree)
    return keep


def save_subset(package, main, original, items, indices, output):
    is_sheet = main.startswith("xl/")
    tree = deepcopy(original)
    listed = tree.find(f"{{{XLS}}}sheets" if is_sheet else f"{{{PPT}}}sldIdLst")
    rows = list(listed)
    for row in rows:
        listed.remove(row)
    for i in indices:
        listed.append(rows[i])
    omitted = {row.get(RID) for i, row in enumerate(rows) if i not in indices}
    excluded_parts = set()
    relname = relations(main)
    reltree = xml(package.read(relname))
    for edge in list(reltree):
        if edge.get("Id") in omitted or edge.get("Type", "").endswith("/calcChain"):
            excluded_parts.add(resolve(main, edge.get("Target")))
            reltree.remove(edge)
    if is_sheet:
        workbook_views(tree, items, indices)
    else:
        strip_presentation_refs(tree, omitted, {rows[i].get("id") for i in indices}, indices != sorted(indices))
    changes = {main: encoded(tree), relname: encoded(reltree)}
    keep = reachable(package, changes, excluded_parts)
    types = xml(package.read("[Content_Types].xml"))
    for entry in list(types):
        if entry.get("PartName") and unquote(entry.get("PartName")).lstrip("/") not in keep:
            types.remove(entry)
    changes["[Content_Types].xml"] = encoded(types)
    if "docProps/app.xml" in keep:
        props = xml(package.read("docProps/app.xml"))
        for entry in list(props):
            if tag(entry) in ("HeadingPairs", "TitlesOfParts"):
                props.remove(entry)
            if tag(entry) == "Slides" and not is_sheet:
                entry.text = str(len(indices))
        changes["docProps/app.xml"] = encoded(props)
    if is_sheet:
        verify_sheet_parts(package, keep, changes, items, indices)
    with ZipFile(output, "w", ZIP_DEFLATED) as result:
        for name in package.namelist():
            if name not in keep:
                continue
            if name in changes:
                result.writestr(name, changes[name])
            else:
                with package.open(name) as origin, result.open(name, "w") as target:
                    shutil.copyfileobj(origin, target, length=1024*1024)
    return output


def split_or_select(op, path, opts, dest):
    from pdf_tools import page_selection
    is_sheet = op.startswith("xlsx-")
    ext = "xlsx" if is_sheet else "pptx"
    main = "xl/workbook.xml" if is_sheet else "ppt/presentation.xml"
    with ZipFile(path) as package:
        check_package(package)
        tree = xml(package.read(main))
        listing = tree.find(f"{{{XLS}}}sheets" if is_sheet else f"{{{PPT}}}sldIdLst")
        if listing is None or len(listing) == 0:
            raise ValueError("This file contains no supported sheets or slides.")
        items = list(listing)
        count = len(items)
        if op == "xlsx-split":
            selections = [[i] for i, item in enumerate(items) if item.get("state", "visible") == "visible"]
        elif op == "pptx-split":
            try:
                size = int(opts.get("size", 1))
            except (TypeError, ValueError):
                size = 0
            if size < 1:
                raise ValueError("Enter a positive whole number of slides per file.")
            selections = [list(range(i, min(i+size, count))) for i in range(0, count, size)]
        else:
            selection = page_selection(opts.get("ranges"), count, required=True)
            if len(set(selection)) != len(selection):
                raise ValueError("Each slide or sheet may appear only once in a selection.")
            if op == "pptx-reorder" and len(selection) != count:
                raise ValueError(f"Include all {count} slides exactly once, or choose Extract slides.")
            selections = [sorted(selection) if is_sheet else selection]
        if not selections:
            raise ValueError("This workbook has no visible sheets to split.")
        if len(selections) > 500:
            raise ValueError("Choose a smaller selection or larger group size to create at most 500 files.")
        outputs = []
        for pos, indices in enumerate(selections, start=1):
            suffix = op.split("-")[1]
            if op == "xlsx-split":
                title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", items[indices[0]].get("name"))
                suffix = f"{pos:03d}-{title}"
            elif op == "pptx-split":
                suffix = f"slides-{indices[0]+1:03d}-{indices[-1]+1:03d}"
            output = dest / f"{path.stem}-{suffix}.{ext}"
            outputs.append(save_subset(package, main, tree, items, indices, output))
        return outputs


def unique_title(wanted, seen):
    title, index = wanted[:31], 1
    while title.casefold() in seen:
        index += 1
        suffix = f" ({index})"
        title = wanted[:31-len(suffix)] + suffix
    seen.add(title.casefold())
    return title


def merge_values(files, dest):
    from openpyxl import Workbook, load_workbook
    from openpyxl.cell import WriteOnlyCell

    result, seen = Workbook(write_only=True), set()
    try:
        for path in files:
            with ZipFile(path) as source:
                check_package(source)
            formulas = load_workbook(path, read_only=True, data_only=False)
            cached = None
            try:
                cached = load_workbook(path, read_only=True, data_only=True)
                if any(s.sheet_state == "visible" for s in formulas.chartsheets):
                    raise ValueError("This workbook includes a chart-only tab. Select a workbook containing data worksheets for a values-only merge.")
                for sheet in formulas.worksheets:
                    if sheet.sheet_state != "visible":
                        continue
                    output = result.create_sheet(unique_title(sheet.title, seen))
                    other = cached[sheet.title]
                    # Read through the actual rows even when the producing app supplied a stale used range.
                    sheet.reset_dimensions()
                    other.reset_dimensions()
                    for original_row, value_row in zip(sheet.rows, other.rows, strict=True):
                        cells = []
                        for cell, value in zip(original_row, value_row, strict=True):
                            if cell.data_type == "f" and value.value is None:
                                raise ValueError(f"{path.name}, {sheet.title}!{cell.coordinate} has no saved formula result. Recalculate and save the workbook in its editor first.")
                            copied = WriteOnlyCell(output, value.value)
                            if value.data_type in ("s", "inlineStr") and isinstance(value.value, str):
                                copied.data_type = "s"
                            cells.append(copied)
                        output.append(cells)
            finally:
                formulas.close()
                if cached is not None:
                    cached.close()
        if not seen:
            raise ValueError("Choose workbooks with at least one visible data sheet.")
        path = dest / f"{files[0].stem}-combined-values.xlsx"
        result.save(path)
        return [path]
    finally:
        # openpyxl's write-only API streams rows through temporary worksheet files.
        for sheet in result.worksheets:
            if sheet._writer and not sheet.closed:
                sheet.close()
                sheet._writer.cleanup()
        result.close()


def run(op: str, files: list[Path], opts: dict, dest: Path) -> list[Path]:
    spec = next((s for s in operations() if s["id"] == op), None)
    if spec is None:
        raise ValueError("Unknown worksheet or slide tool.")
    if len(files) < spec["minFiles"] or (not spec["multiple"] and len(files) != 1):
        raise ValueError("Choose the required number of input files.")
    if any(path.suffix[1:].lower() not in spec["inputs"] for path in files):
        raise ValueError("Choose a supported XLSX or PPTX file.")
    return merge_values(files, dest) if op == "xlsx-merge-values" else split_or_select(op, files[0], opts, dest)

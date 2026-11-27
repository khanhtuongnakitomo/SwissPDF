"""Behavior checks using genuine Office and PDF fixtures in temporary directories."""

import csv
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

import pymupdf
from docx import Document
from openpyxl import Workbook, load_workbook
from PIL import Image
from pptx import Presentation

try:
    from . import office
except ImportError:
    import office


class OfficeConversions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.word = self.root / "Ghi chú.docx"
        doc = Document()
        doc.add_paragraph("First paragraph")
        table = doc.add_table(1, 2)
        table.cell(0, 0).text, table.cell(0, 1).text = "Số lượng", "17"
        image = BytesIO()
        Image.new("RGB", (12, 16), "orange").save(image, "PNG")
        image.seek(0)
        doc.add_picture(image)
        doc.add_paragraph("Last paragraph")
        doc.save(self.word)
        self.sheet = self.root / "Budget.xlsx"
        wb = Workbook()
        wb.active.title = "Travel"
        wb.active.append(["Mục", 17, "=1+2"])
        wb.create_sheet("Notes").append(["Taxi", 3])
        wb.save(self.sheet)
        self.slides = self.root / "Lecture.pptx"
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = "Introduction"
        slide.placeholders[1].text = "Week one"
        deck.save(self.slides)

    def run_tool(self, op, files, opts=None):
        dest = Path(tempfile.mkdtemp(dir=self.root))
        return office.run(op, files, opts or {}, dest)

    def convert(self, file, target):
        return self.run_tool("convert-office", [file], {"target": target})[0]

    def test_six_directions_keep_editable_content(self):
        result = load_workbook(self.convert(self.word, "xlsx"))
        self.assertEqual(list(result.active.values)[1], ("Số lượng", "17"))
        result.close()
        result = Presentation(self.convert(self.word, "pptx"))
        self.assertTrue(any(shape.has_table and shape.table.cell(0, 0).text == "Số lượng"
                            for slide in result.slides for shape in slide.shapes))
        doc = Document(self.convert(self.sheet, "docx"))
        self.assertEqual([t.cell(0, 0).text for t in doc.tables], ["Mục", "Taxi"])
        self.assertEqual(doc.tables[0].cell(0, 2).text, "=1+2")
        result = Presentation(self.convert(self.sheet, "pptx"))
        self.assertEqual(len(result.slides), 2)
        self.assertEqual(result.slides[1].shapes[-1].table.cell(0, 0).text, "Taxi")
        doc = Document(self.convert(self.slides, "docx"))
        self.assertIn("Week one", [p.text for p in doc.paragraphs])
        book = load_workbook(self.convert(self.slides, "xlsx"))
        self.assertEqual(list(book.active.values), [("Introduction",), ("Week one",)])
        book.close()

    def test_csv_tsv_quoting_unicode_and_formula_strings(self):
        source = self.root / "Names.CSV"
        source.write_text('City,Notes\r\n"Hà Nội","a,b"\r\nCần Thơ,=SUM(C3)\r\n', encoding="utf-8-sig", newline="")
        book = load_workbook(self.convert(source, "xlsx"))
        self.assertEqual(book.active["B2"].value, "a,b")
        self.assertEqual(book.active["B3"].data_type, "s")
        book.close()
        result = self.convert(source, "tsv")
        with result.open(encoding="utf-8-sig", newline="") as stream:
            self.assertEqual(list(csv.reader(stream, delimiter="\t"))[1], ["Hà Nội", "a,b"])
        with self.assertRaisesRegex(ValueError, "single sheet"):
            self.convert(self.sheet, "csv")
        sheets = self.run_tool("export-sheets", [self.sheet], {"format": "tsv"})
        self.assertEqual([p.name for p in sheets], ["01-Travel.tsv", "02-Notes.tsv"])
        self.assertEqual(sheets[1].read_text(encoding="utf-8-sig").strip(), "Taxi\t3")

    def test_word_extract_split_merge_and_media(self):
        result, = self.run_tool("extract-docx", [self.word], {"ranges": "2-3"})
        doc = Document(result)
        self.assertEqual(doc.tables[0].cell(0, 0).text, "Số lượng")
        self.assertEqual(len(doc.inline_shapes), 1)
        self.assertNotIn("First paragraph", [p.text for p in doc.paragraphs])
        parts = self.run_tool("split-docx", [self.word], {"size": 2})
        self.assertEqual(len(parts), 2)
        merged, = self.run_tool("merge-docx", parts)
        combined = Document(merged)
        self.assertEqual(combined.paragraphs[-1].text, "Last paragraph")
        self.assertEqual(len(combined.inline_shapes), 1)
        self.assertEqual(combined.tables[0].cell(0, 0).text, "Số lượng")
        with self.assertRaisesRegex(ValueError, "4 body items"):
            self.run_tool("extract-docx", [self.word], {"ranges": "6"})

    def test_pdf_to_editable_office_or_image_slides(self):
        path = self.root / "Notes.pdf"
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_text((50, 50), "Page one")
            for x in (50, 125, 200):
                page.draw_line((x, 80), (x, 140))
            for y in (80, 110, 140):
                page.draw_line((50, y), (200, y))
            for x, y, value in [(55, 100, "Item"), (130, 100, "Qty"), (55, 130, "Pen"), (130, 130, "7")]:
                page.insert_text((x, y), value)
            pdf.new_page().insert_text((50, 70), "Page two")
            pdf.save(path)
        docx, = self.run_tool("pdf-to-office", [path], {"target": "docx"})
        doc = Document(docx)
        self.assertIn("Page two", [p.text for p in doc.paragraphs])
        self.assertEqual(doc.tables[0].cell(1, 1).text, "7")
        sheet, = self.run_tool("pdf-to-office", [path], {"target": "xlsx"})
        wb = load_workbook(sheet)
        self.assertEqual(wb.sheetnames, ["Page 1", "Page 2"])
        self.assertIn(("Pen", "7"), list(wb.worksheets[0].values))
        wb.close()
        ppt, = self.run_tool("pdf-to-office", [path], {"target": "pptx"})
        self.assertIn("Page two", [shape.text for slide in Presentation(ppt).slides for shape in slide.shapes if shape.has_text_frame])
        ppt, = self.run_tool("pdf-slides", [path])
        images = Presentation(ppt).slides
        self.assertEqual(len(images), 2)
        self.assertGreater(len(images[0].shapes[0].image.blob), 100)

    @unittest.skipUnless(office.find_soffice(), "LibreOffice is unavailable")
    def test_native_office_filters_and_printed_pages(self):
        cases = [(self.word, "odt", "doc"), (self.sheet, "ods", "xls"), (self.slides, "odp", "ppt")]
        for source, odf, legacy in cases:
            with self.subTest(source=source.suffix):
                odf_file = self.convert(source, odf)
                legacy_file = self.convert(odf_file, legacy)
                recovered = self.convert(legacy_file, source.suffix[1:])
                pdf = self.convert(recovered, "pdf")
                with pymupdf.open(pdf) as result:
                    self.assertTrue(any(page.get_text().strip() for page in result))
        doc = Document()
        doc.add_paragraph("FIRST")
        doc.add_page_break()
        doc.add_paragraph("SECOND")
        paged = self.root / "Paged.docx"
        doc.save(paged)
        out, = self.run_tool("cut-office-pages", [paged], {"ranges": "2,1"})
        with pymupdf.open(out) as result:
            self.assertEqual(len(result), 2)
            self.assertIn("SECOND", result[0].get_text())
            self.assertIn("FIRST", result[1].get_text())


if __name__ == "__main__":
    unittest.main()

import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Font
from pptx import Presentation
from pptx.util import Inches
from PIL import Image

import office_parts as tools


class OfficePartsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "out"
        self.out.mkdir()
        self.image = self.root / "picture.png"
        Image.new("RGB", (24, 16), "red").save(self.image)

    def slides(self):
        path = self.root / "deck.pptx"
        deck = Presentation()
        for i in range(1, 4):
            s = deck.slides.add_slide(deck.slide_layouts[5])
            s.shapes.title.text = f"Slide {i}"
            s.notes_slide.notes_text_frame.text = f"Speaker note {i}"
            if i == 2:
                s.shapes.add_picture(str(self.image), Inches(1), Inches(2))
        deck.save(path)
        return path

    def book(self):
        path = self.root / "book.xlsx"
        book = Workbook()
        first = book.active
        first.title = "Source Data"
        first.append(["Total"])
        first.append([125])
        first["A1"].font = Font(bold=True)
        chart = BarChart()
        chart.add_data(Reference(first, min_col=1, min_row=2, max_row=2))
        first.add_chart(chart, "C3")
        second = book.create_sheet("Summary")
        second["A1"] = "='Source Data'!A2*2"
        third = book.create_sheet("Auxiliary")
        third["B1"] = "Hidden text"
        third.sheet_state = "hidden"
        book.active = 1
        book.save(path)
        return path

    def test_slide_extraction_notes_order_image_and_orphans(self):
        path = self.slides()
        original = path.read_bytes()
        extracted = tools.run("pptx-extract", [path], {"ranges":"2"}, self.out)[0]
        out = Presentation(extracted)
        self.assertEqual(len(out.slides), 1)
        self.assertEqual(out.slides[0].shapes.title.text, "Slide 2")
        self.assertEqual(out.slides[0].notes_slide.notes_text_frame.text, "Speaker note 2")
        self.assertTrue(any(s.shape_type == 13 for s in out.slides[0].shapes))
        with ZipFile(extracted) as pkg:
            self.assertNotIn("ppt/slides/slide1.xml", pkg.namelist())
        reordered = tools.run("pptx-reorder", [path], {"ranges":"3-1"}, self.out)[0]
        self.assertEqual([s.shapes.title.text for s in Presentation(reordered).slides], ["Slide 3", "Slide 2", "Slide 1"])
        split = tools.run("pptx-split", [path], {"size":"2"}, self.out)
        self.assertEqual([len(Presentation(p).slides) for p in split], [2, 1])
        with self.assertRaisesRegex(ValueError, "all 3"):
            tools.run("pptx-reorder", [path], {"ranges":"1, 3"}, self.out)
        self.assertEqual(path.read_bytes(), original)

    def test_linked_slides_require_destinations(self):
        path = self.slides()
        source = Presentation(path)
        source.slides[0].shapes.title.click_action.target_slide = source.slides[2]
        source.save(path)
        with self.assertRaisesRegex(ValueError, "links to an omitted"):
            tools.run("pptx-extract", [path], {"ranges":"1"}, self.out)
        output = tools.run("pptx-extract", [path], {"ranges":"1, 3"}, self.out)[0]
        copy = Presentation(output)
        self.assertEqual(copy.slides[0].shapes.title.click_action.target_slide.shapes.title.text, "Slide 3")

    def test_worksheets_preserve_charts_styles_formulas_and_active_tab(self):
        path = self.book()
        original = path.read_bytes()
        result = tools.run("xlsx-extract", [path], {"ranges":"1, 2"}, self.out)[0]
        copied = load_workbook(result)
        self.assertEqual(copied.sheetnames, ["Source Data", "Summary"])
        self.assertEqual(copied.active.title, "Summary")
        self.assertEqual(copied["Summary"]["A1"].value, "='Source Data'!A2*2")
        self.assertEqual(copied["Source Data"]["A2"].value, 125)
        self.assertTrue(copied["Source Data"]["A1"].font.bold)
        self.assertEqual(len(copied["Source Data"]._charts), 1)
        copied.close()
        with self.assertRaisesRegex(ValueError, "omitted sheet"):
            tools.run("xlsx-extract", [path], {"ranges":"2"}, self.out)
        with self.assertRaisesRegex(ValueError, "visible sheet"):
            tools.run("xlsx-extract", [path], {"ranges":"3"}, self.out)
        self.assertEqual(path.read_bytes(), original)
        book = load_workbook(path)
        book["Summary"]["A1"] = 250
        book.save(path)
        parts = tools.run("xlsx-split", [path], {}, self.out)
        self.assertEqual(len(parts), 2)
        for p, title in zip(parts, ["Source Data", "Summary"]):
            wb = load_workbook(p)
            self.assertEqual(wb.sheetnames, [title])
            self.assertEqual(wb.active.title, title)
            wb.close()

    def test_merge_values_handles_duplicate_names_formula_cache_and_literals(self):
        import xlsxwriter
        files = []
        for i in (1, 2):
            path = self.root / f"set-{i}.xlsx"
            files.append(path)
            with xlsxwriter.Workbook(path) as wb:
                ws = wb.add_worksheet("Records")
                ws.write_number("A1", i)
                ws.write_formula("B1", "=A1+5", None, i+5)
                ws.write_string("C1", "=literal")
                ws.write_string("D1", "#REF!")
                hidden = wb.add_worksheet("Private")
                hidden.hide()
        out = tools.run("xlsx-merge-values", files, {}, self.out)[0]
        book = load_workbook(out)
        self.assertEqual(book.sheetnames, ["Records", "Records (2)"])
        for ws, expected in zip(book, (6, 7)):
            self.assertEqual(ws["B1"].value, expected)
            self.assertEqual(ws["C1"].data_type, "s")
            self.assertEqual(ws["D1"].data_type, "s")
        book.close()
        with self.assertRaisesRegex(ValueError, "no saved formula result"):
            tools.run("xlsx-merge-values", [files[0], self.book()], {}, self.out)


if __name__ == "__main__":
    unittest.main()

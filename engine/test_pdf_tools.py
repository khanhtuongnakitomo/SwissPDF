import base64
import io
import tempfile
import unittest
from pathlib import Path

import pymupdf as pdf
from PIL import Image

import pdf_tools as tools


class PdfWorkbenchTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "source.pdf"
        with pdf.open() as doc:
            for text in ("First confidential line", "Second page", "Third page"):
                doc.new_page(width=300, height=400).insert_text((50, 80), text, fontsize=16)
            doc.set_toc([[1, "Start", 1]])
            doc.embfile_add("attachment.txt", b"confidential")
            doc.save(self.source)
        self.original = self.source.read_bytes()
        self.image = self.root / "portrait.png"
        Image.new("RGBA", (150, 200), (255, 0, 0, 128)).save(self.image)
        self.number = 0

    def job(self, op, opts=None, files=None):
        self.number += 1
        dest = self.root / str(self.number)
        dest.mkdir()
        result = tools.run(op, files or [self.source], opts or {}, dest)
        self.assertTrue(all(p.is_file() and p.parent == dest for p in result))
        self.assertEqual(self.original, self.source.read_bytes())
        return result

    def pages(self, paths):
        result = []
        for path in paths:
            with pdf.open(path) as doc:
                result.extend(page.get_text().strip() for page in doc)
        return result

    def test_organization_orders_ranges_and_bookmarks(self):
        original = self.pages([self.source])
        merged = self.job("pdf-merge", files=[self.source, self.source])
        self.assertEqual(self.pages(merged), original * 2)
        with pdf.open(merged[0]) as doc:
            self.assertEqual([row[2] for row in doc.get_toc()], [1, 4])
        self.assertEqual(self.pages(self.job("pdf-extract", {"pages": "2-3"})), original[1:])
        self.assertEqual(self.pages(self.job("pdf-reorder", {"pages": "3-1, 3"})), original[::-1] + original[2:])
        self.assertEqual(self.pages(self.job("pdf-delete", {"pages": "2"})), [original[0], original[2]])
        pieces = self.job("pdf-split", {"size": 2})
        self.assertEqual(len(pieces), 2)
        self.assertEqual(self.pages(pieces), original)
        with pdf.open(self.job("pdf-rotate", {"angle":"90", "pages":"2,2"})[0]) as doc:
            self.assertEqual([p.rotation for p in doc], [0, 90, 0])
        for bad in ("0", "88", "1,2,", "garbage", ""):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.job("pdf-extract", {"pages":bad})
        with self.assertRaises(ValueError):
            self.job("pdf-delete", {"pages":"1-3"})

    def test_searchable_replacement_and_redaction(self):
        result = self.job("pdf-replace", {"find":"CONFIDENTIAL", "replacement":"public"})
        self.assertEqual(self.pages(result)[0].replace("\n", " ").split().count("public"), 1)
        self.assertNotIn("confidential", self.pages(result)[0])
        self.assertIn("First", self.pages(result)[0])
        with self.assertRaisesRegex(ValueError, "No matching"):
            self.job("pdf-replace", {"find":"absent", "replacement":"unused"})
        with pdf.open(self.source) as original:
            rect = original[0].search_for("confidential")[0]
        redacted = self.job("pdf-redact", {"find":"confidential"})
        with pdf.open(redacted[0]) as doc:
            self.assertFalse(doc.embfile_names())
            self.assertTrue(all(not p.get_text() for p in doc))
            pix = doc[0].get_pixmap()
            self.assertLess(max(pix.pixel(int((rect.x0+rect.x1)/2), int((rect.y0+rect.y1)/2))), 4)
        with pdf.open(self.job("pdf-redact-area", {"pages":"2", "left":0, "top":0, "right":50, "bottom":50})[0]) as doc:
            self.assertLess(max(doc[1].get_pixmap().pixel(100, 100)), 4)
            self.assertGreater(min(doc[0].get_pixmap().pixel(100, 100)), 240)

    def test_page_text_numbering_and_positions(self):
        rotated = self.job("pdf-rotate", {"angle":"90", "pages":"2"})
        result = self.job("pdf-add-text", {"text":"Signed", "position":"Custom point", "x":25, "y":60, "pages":"2"},
                          files=rotated)
        self.assertNotIn("Signed", self.pages(result)[0])
        with pdf.open(result[0]) as doc:
            page = doc[1]
            bounds = page.search_for("Signed")[0] * page.rotation_matrix
            self.assertAlmostEqual(bounds.x0/page.rect.width, .25, delta=.04)
            self.assertAlmostEqual(bounds.y0/page.rect.height, .60, delta=.05)
        self.assertTrue(all("DRAFT" in page for page in self.pages(self.job("pdf-watermark", {"text":"DRAFT"}))))
        numbered = self.pages(self.job("pdf-number", {"start":7}))
        self.assertTrue(all(str(i) in text for i, text in enumerate(numbered, 7)))

    def test_password_roundtrip_and_compression(self):
        locked = self.job("pdf-protect", {"password":"example password"})
        with pdf.open(locked[0]) as doc:
            self.assertTrue(doc.needs_pass)
            self.assertFalse(doc.authenticate("incorrect"))
            self.assertTrue(doc.authenticate("example password"))
            self.assertIn("AES", doc.metadata["encryption"])
        with self.assertRaisesRegex(ValueError, "incorrect"):
            self.job("pdf-unlock", {"password":"incorrect"}, locked)
        unlocked = self.job("pdf-unlock", {"password":"example password"}, locked)
        self.assertEqual(self.pages(unlocked), self.pages([self.source]))
        for mode in ("Lossless", "Downsample images"):
            compressed = self.job("pdf-compress", {"mode":mode})
            self.assertEqual(self.pages(compressed), self.pages([self.source]))
            self.assertLessEqual(compressed[0].stat().st_size, self.source.stat().st_size)

    def test_image_roundtrip_transparency_orientation_and_preview(self):
        animated = self.root / "book.tiff"
        with Image.new("RGB", (40,20), "green") as green, Image.new("RGB", (40,20), "blue") as blue:
            green.save(animated, save_all=True, append_images=[blue])
        result = self.job("images-to-pdf", files=[self.image, animated])
        with pdf.open(result[0]) as doc:
            self.assertEqual(len(doc), 3)
            self.assertAlmostEqual(doc[0].rect.width/doc[0].rect.height, .75, places=2)
            self.assertGreater(doc[0].get_pixmap().pixel(1, 1)[1], 110)
        for fmt in ["png", "jpg", "webp", "tiff", "bmp"]:
            path = self.job("pdf-to-images", {"target":fmt, "dpi":"72", "pages":"1"}, result)[0]
            with Image.open(path) as image:
                self.assertEqual(image.size, (113, 150))
            path = self.job("image-convert", {"target":fmt}, [self.image])[0]
            with Image.open(path) as image:
                self.assertEqual(image.size, (150, 200))
        for path, page, count in [(self.source, 2, 3), (self.image, 1, 1), (animated, 2, 2)]:
            thumbnail = tools.preview(path,page)
            self.assertEqual(thumbnail["pages"], count)
            with Image.open(io.BytesIO(base64.b64decode(thumbnail["dataUrl"].split(",")[1]))) as img:
                self.assertLessEqual(max(img.size), 1024)
        with self.assertRaises(ValueError):
            tools.preview(self.source, 99)

    @unittest.skipUnless(tools.tessdata_dir(), "English OCR model is not installed")
    def test_ocr_mixed_document_roundtrip(self):
        with pdf.open(self.source) as orig:
            scan = self.root / "scan.pdf"
            with pdf.open() as doc:
                new = doc.new_page(width=300, height=400)
                new.insert_image(new.rect, pixmap=orig[1].get_pixmap(dpi=200))
                doc.insert_pdf(orig, from_page=2, to_page=2)
                doc.save(scan)
        self.assertEqual(self.pages([scan])[0], "")
        recognized = self.job("pdf-ocr", files=[scan])
        result = self.pages(recognized)
        self.assertIn("Second page", result[0])
        self.assertEqual(result[1], "Third page")


if __name__ == "__main__":
    unittest.main()

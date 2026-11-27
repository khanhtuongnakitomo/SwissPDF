import concurrent.futures
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from PIL import Image
from docx import Document
from openpyxl import Workbook

import worker


class OutputHandling(unittest.TestCase):
    def test_mixed_office_batch_with_matching_stems_and_a_bad_input(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, sheet = root / "Report.docx", root / "Report.xlsx"
            doc = Document()
            doc.add_paragraph("Document contents")
            doc.save(source)
            workbook = Workbook()
            workbook.active.append(["Workbook contents"])
            workbook.save(sheet)
            output = root / "out"
            output.mkdir()
            bad = root / "damaged.docx"
            bad.write_bytes(b"Invalid document")
            args = dict(action="run", op="convert-office", files=[str(source), str(bad)],
                        opts={"target":"txt"}, destination=str(output))
            with self.assertRaisesRegex(ValueError, "damaged.docx"):
                worker.dispatch(args)
            self.assertEqual(list(output.iterdir()), [])
            args["files"] = [str(source), str(sheet)]
            saved = [Path(name) for name in worker.dispatch(args)["files"]]
            self.assertEqual(len(set(saved)), 2)
            self.assertIn("Document contents", saved[0].read_text(encoding="utf-8-sig"))
            self.assertIn("Workbook contents", saved[1].read_text(encoding="utf-8-sig"))

    def test_simultaneous_exports_preserve_existing_names(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "Bản gốc.png"
            Image.new("RGB", (32, 32), "navy").save(source)
            original = source.read_bytes()
            args = dict(action="run", op="images-to-pdf", files=[str(source)], opts={}, destination="")
            reserved = root / (source.stem + "-images.pdf")
            reserved.write_bytes(b"Existing file")
            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                outputs = list(pool.map(lambda _: worker.dispatch(args)["files"][0], range(2)))
            self.assertEqual(len(set(outputs)), 2)
            self.assertTrue(all(Path(name).read_bytes().startswith(b"%PDF") for name in outputs))
            self.assertTrue(all(Path(name).parent == root for name in outputs))
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual(reserved.read_bytes(), b"Existing file")
            self.assertFalse(list(root.glob(".swisspdf-*")))

    def test_failed_conversion_discards_partial_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "Example.pdf"
            source.write_bytes(b"Input")
            module = Mock()
            def fail(op, files, options, staging):
                (staging / "first.pdf").write_bytes(b"Partial output")
                raise ValueError("Cannot read second page")
            module.run.side_effect = fail
            spec = dict(id="split", multiple=False, inputs=["pdf"], options=[])
            request = dict(op="split", files=[str(source)], opts={}, destination=str(root))
            with self.assertRaisesRegex(ValueError, "second page"):
                worker.process_job(request, {"split": (module, spec)})
            self.assertEqual(list(root.iterdir()), [source])


if __name__ == "__main__":
    unittest.main()


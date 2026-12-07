# -*- coding: utf-8 -*-
import tempfile
import unittest
from pathlib import Path

from acustic.io import csvio
from acustic.model.schema import demo_project


class TestCsvIo(unittest.TestCase):
    def test_write_and_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = demo_project()
            paths = csvio.write_all(p, tmp)
            self.assertEqual(len(paths), 4)
            table = csvio.read_table(paths["representatives"])
            self.assertEqual(len(table), len(p.representatives))
            self.assertIn("representative_id", table.header)

    def test_semicolon_and_cp1251(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "markings.csv"
            text = ("recording_id;representative_id;onset;offset;note\n"
                    "r1;rep1;1,5;2,5;помеха\n")
            path.write_bytes(text.encode("cp1251"))
            table = csvio.read_table(path)
            self.assertEqual(table.delimiter, ";")
            self.assertEqual(table.encoding, "cp1251")
            self.assertEqual(table.rows[0]["representative_id"], "rep1")

    def test_quoted_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.csv"
            path.write_text(
                'representative_id,name,class_id\nr1,"АК-102, мод.",weapon\n',
                encoding="utf-8")
            table = csvio.read_table(path)
            self.assertEqual(table.rows[0]["name"], "АК-102, мод.")
            self.assertEqual(table.rows[0]["class_id"], "weapon")

    def test_empty_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty.csv"
            path.write_text("", encoding="utf-8")
            with self.assertRaises(csvio.CsvError):
                csvio.read_table(path)


if __name__ == "__main__":
    unittest.main()

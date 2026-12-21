# -*- coding: utf-8 -*-
import tempfile
import unittest
from pathlib import Path
from acustic.io import csvio


class TestCsvio(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t.csv"
            cols = ["a", "b"]
            rows = [{"a": "1", "b": "x"}, {"a": "2", "b": "y"}]
            csvio.write_table(path, cols, rows)
            table = csvio.read_table(path)
            self.assertEqual(table.header, cols)
            self.assertEqual(table.rows[1]["b"], "y")

    def test_cp1251_detected(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t.csv"
            path.write_bytes("a,b\n1,привет\n".encode("cp1251"))
            table = csvio.read_table(path)
            self.assertEqual(table.rows[0]["b"], "привет")

    def test_semicolon_sniff(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t.csv"
            path.write_text("a;b;c\n1;2;3\n", encoding="utf-8")
            table = csvio.read_table(path)
            self.assertEqual(table.delimiter, ";")
            self.assertEqual(table.rows[0]["c"], "3")

    def test_extras_ignored(self):
        s = csvio.csv_string(["a"], [{"a": "1", "z": "drop"}])
        self.assertNotIn("drop", s)


if __name__ == "__main__":
    unittest.main()

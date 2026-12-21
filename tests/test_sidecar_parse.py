# -*- coding: utf-8 -*-
import unittest
from acustic.io import sidecar
from acustic.model.schema import Project, Representative


class TestParse(unittest.TestCase):
    def test_tab_header(self):
        text = "onset\toffset\trepresentative\tclass\n0.1\t0.5\tDog\tAnimals\n"
        rows = sidecar.parse_rows(text)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["label"], "Dog")
        self.assertAlmostEqual(rows[0]["onset"], 0.1)

    def test_decimal_comma_with_semicolon(self):
        # разделитель — точка с запятой, десятичная часть — запятая
        text = "start;end;label\n0,1;0,9;cat\n"
        rows = sidecar.parse_rows(text)
        self.assertEqual(len(rows), 1)
        self.assertAlmostEqual(rows[0]["onset"], 0.1)
        self.assertAlmostEqual(rows[0]["offset"], 0.9)
        self.assertEqual(rows[0]["label"], "cat")

    def test_invalid_skipped(self):
        text = "onset,offset,label\n0.5,0.5,x\n0.9,0.1,y\n0.1,0.4,ok\n"
        rows = sidecar.parse_rows(text)
        self.assertEqual([r["label"] for r in rows], ["ok"])

    def test_resolve_alias(self):
        p = Project()
        p.representatives = [Representative("dog", "Dog", "animals")]
        p.aliases = {"puppy": "dog"}
        self.assertEqual(sidecar.resolve_label_id(p, "puppy"), "dog")
        self.assertEqual(sidecar.resolve_label_id(p, "Dog"), "dog")
        self.assertEqual(sidecar.resolve_label_id(p, "unknown"), "")


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
"""Классы не требуют группы."""
import tempfile
import unittest
from pathlib import Path
from acustic.model.project import ProjectController

ROOT = Path(__file__).resolve().parent.parent


class TestClassWithoutGroup(unittest.TestCase):
    def test_create_ungrouped(self):
        with tempfile.TemporaryDirectory() as d:
            c = ProjectController()
            c.create(Path(d) / "proj", demo=False)
            rep = c.add_representative("Birds", "")
            self.assertEqual(rep.class_id, "")

    def test_delete_group_leaves_ungrouped(self):
        with tempfile.TemporaryDirectory() as d:
            c = ProjectController()
            c.create(Path(d) / "proj", demo=False)
            c.add_class("g", "Природа")
            rep = c.add_representative("Birds", "g")
            c.delete_class("g")
            self.assertEqual(c.project.find_representative(rep.id).class_id, "")
            self.assertIsNone(c.project.find_class("unassigned"))


class TestTreeButtons(unittest.TestCase):
    def test_add_class_enabled_without_group(self):
        src = (ROOT / "acustic" / "ui" / "tree.py").read_text(encoding="utf-8")
        self.assertIn("self.btn_add_rep.setEnabled(opened)", src)


if __name__ == "__main__":
    unittest.main()

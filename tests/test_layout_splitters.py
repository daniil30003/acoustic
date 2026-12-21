# -*- coding: utf-8 -*-
"""Левый и правый блоки двигаются, поля не обрезаются."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def src(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class TestSplitters(unittest.TestCase):
    def test_sampling_splitter(self):
        text = src("acustic/ui/sampling.py")
        self.assertIn("QSplitter(Qt.Horizontal)", text)
        self.assertIn("splitter.addWidget(left)", text)
        self.assertNotIn("root.addWidget(right_wrap, 1)", text)

    def test_synth_splitter(self):
        text = src("acustic/ui/synth.py")
        self.assertIn("QSplitter(Qt.Horizontal)", text)
        self.assertNotIn("left.setFixedWidth(380)", text)

    def test_export_splitter(self):
        text = src("acustic/ui/export.py")
        self.assertIn("QSplitter(Qt.Horizontal)", text)
        self.assertNotIn("left.setFixedWidth(330)", text)

    def test_spin_min_width(self):
        text = src("acustic/ui/sampling.py")
        self.assertIn("setMinimumWidth(76)", text)


if __name__ == "__main__":
    unittest.main()

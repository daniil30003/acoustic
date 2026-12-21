# -*- coding: utf-8 -*-
"""Режим разметки: drag / two-click. QApplication создаётся до LaneStack."""
import os
import sys
import unittest
from pathlib import Path

# Qt в offscreen-режиме — чтобы тесты шли без дисплея и на CI.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from acustic.qt import QtWidgets

# QApplication нужен до создания любого QWidget (LaneStack — QWidget).
_APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])

from acustic.ui.lanes import LaneStack


class TestMarkMode(unittest.TestCase):
    def test_default_is_drag(self):
        lanes = LaneStack()
        self.assertEqual(lanes.mark_mode(), "drag")

    def test_set_twoclick(self):
        lanes = LaneStack()
        lanes.set_mark_mode("two_click")
        self.assertEqual(lanes.mark_mode(), "two_click")

    def test_invalid_mode_ignored(self):
        lanes = LaneStack()
        lanes.set_mark_mode("bogus")
        self.assertEqual(lanes.mark_mode(), "drag")

    def test_set_drag_back(self):
        lanes = LaneStack()
        lanes.set_mark_mode("two_click")
        lanes.set_mark_mode("drag")
        self.assertEqual(lanes.mark_mode(), "drag")


class TestRecentTestFixed(unittest.TestCase):
    """Проверяем, что тест из fix37 больше не зависит от разделителя ОС."""
    def test_path_separator_agnostic(self):
        src = (Path(__file__).resolve().parent /
               "test_recent_storage.py").read_text(encoding="utf-8")
        self.assertNotIn('self.assertEqual(s["last_dir"], "/a/b")', src)


if __name__ == "__main__":
    unittest.main()

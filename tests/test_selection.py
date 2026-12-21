# -*- coding: utf-8 -*-
"""Новая логика выделения: пустое ЛКМ -> select, create-режим убран."""
import unittest
from pathlib import Path

from acustic.ui.hittest import press_action


class TestPressAction(unittest.TestCase):
    def test_empty_left_is_select_not_create(self):
        self.assertEqual(press_action("", "move", False, False), "select")

    def test_empty_shift_still_select(self):
        self.assertEqual(press_action("", "move", True, False), "select")

    def test_ruler_is_scrub(self):
        self.assertEqual(press_action("", "move", False, True), "scrub")

    def test_mark_edge_left(self):
        self.assertEqual(press_action("m1", "left", False, False), "left")

    def test_mark_edge_right(self):
        self.assertEqual(press_action("m1", "right", False, False), "right")

    def test_mark_center_is_move(self):
        self.assertEqual(press_action("m1", "move", False, False), "move")

    def test_mark_center_ctrl_is_copy(self):
        self.assertEqual(press_action("m1", "move", False, False, copy=True), "copy")


class TestNoCreateMode(unittest.TestCase):
    """После fix40 в waveform.py не должно остаться режима create."""

    def test_waveform_no_create_mode(self):
        src = (Path(__file__).resolve().parent.parent /
               "acustic" / "ui" / "waveform.py").read_text(encoding="utf-8")
        self.assertNotIn('elif action == "create":', src)
        self.assertNotIn('self._mode == "create"', src)
        self.assertNotIn('self._mode = "create"', src)
        self.assertNotIn("_create_preview", src)

    def test_marking_uses_class_dialog(self):
        src = (Path(__file__).resolve().parent.parent /
               "acustic" / "ui" / "marking.py").read_text(encoding="utf-8")
        self.assertIn("_create_with_class_dialog", src)
        self.assertIn("PickClassDialog", src)
        self.assertIn("Выделить как элемент класса", src)


if __name__ == "__main__":
    unittest.main()

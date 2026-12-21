# -*- coding: utf-8 -*-
"""Единая модель жестов: пусто -> создать, занято -> править."""
import unittest
from pathlib import Path

from acustic.ui.hittest import press_action, merge_span

ROOT = Path(__file__).resolve().parent.parent


def src(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def body(text, name, next_name):
    start = text.index("def {}(".format(name))
    end = text.index("def {}(".format(next_name), start)
    return text[start:end]


class TestPressAction(unittest.TestCase):
    def test_ruler_scrubs(self):
        self.assertEqual(press_action("m", "move", False, True), "scrub")

    def test_shift_selects(self):
        self.assertEqual(press_action("m", "move", True, False), "select")

    def test_empty_creates(self):
        self.assertEqual(press_action("", None, False, False), "select")

    def test_body_moves(self):
        self.assertEqual(press_action("m", "move", False, False), "move")

    def test_edges_trim(self):
        self.assertEqual(press_action("m", "left", False, False), "left")
        self.assertEqual(press_action("m", "right", False, False), "right")

    def test_ctrl_copies(self):
        self.assertEqual(press_action("m", "move", False, False, True), "copy")


class TestMergeSpan(unittest.TestCase):
    def test_same_class_union(self):
        marks = [{"id": "a", "lane": "L", "onset": 1.0, "offset": 4.0},
                 {"id": "b", "lane": "L", "onset": 3.5, "offset": 5.0},
                 {"id": "c", "lane": "OTHER", "onset": 3.5, "offset": 9.0}]
        a, b, ids = merge_span(marks, "L", 3.0, 3.6, ignore="b")
        self.assertEqual(ids, {"a"})
        self.assertAlmostEqual(a, 1.0)
        self.assertAlmostEqual(b, 4.0)

    def test_no_overlap(self):
        marks = [{"id": "a", "lane": "L", "onset": 10.0, "offset": 11.0}]
        _a, _b, ids = merge_span(marks, "L", 0.0, 1.0)
        self.assertEqual(ids, set())


class TestWaveWiring(unittest.TestCase):
    def setUp(self):
        self.text = src("acustic/ui/waveform.py")

    def test_uses_press_action(self):
        self.assertIn("press_action(", self.text)
        self.assertIn("merge_span(", self.text)

    def test_press_signature_and_modifiers(self):
        self.assertIn("def _press(self, time, x, y, modifiers=None)", self.text)
        self.assertIn("pos.y(), event.modifiers()", " ".join(self.text.split()))

    def test_edit_modes_present(self):
        self.assertIn("self._mode = action", self.text)
        for mode in ("create", "select", "scrub"):
            self.assertIn('self._mode = "{}"'.format(mode), self.text)
        move = body(self.text, "_move", "_release")
        for mode in ("move", "copy", "left", "right"):
            self.assertIn('"{}"'.format(mode), move)

    def test_middle_pans(self):
        self.assertIn("_pan_start", body(self.text, "_middle", "_press"))

    def test_create_emits_signal(self):
        self.assertNotIn("self.createRequested.emit(a, b)", self.text)

    def test_copy_signal(self):
        self.assertIn("markingCopied = Signal(str, float, float)", self.text)

    def test_no_gesture_tooltip(self):
        self.assertNotIn("setToolTip", self.text)


class TestMarkingWiring(unittest.TestCase):
    def setUp(self):
        self.text = src("acustic/ui/marking.py")

    def test_class_chip_and_digits(self):
        self.assertIn("self.class_chip", self.text)
        self.assertIn("_set_class_by_index", self.text)
        self.assertIn("range(1, 10)", self.text)

    def test_overview_replaces_scrollbar(self):
        self.assertIn("self.overview = Overview()", self.text)
        self.assertNotIn("self.scroll = QtWidgets.QScrollBar", self.text)

    def test_collapsible_rail(self):
        self.assertIn("def set_left_visible", self.text)
        self.assertIn("self.files_panel", self.text)

    def test_no_inapp_hints(self):
        self.assertNotIn("self.wave.setToolTip", self.text)
        self.assertNotIn("hint.setEnabled(False)", self.text)

    def test_keyboard_extras(self):
        for key in ('"["', '"]"', '"L"', '"Home"', "Ctrl+Down", "Ctrl+Up"):
            self.assertIn(key, self.text)


class TestLanes(unittest.TestCase):
    def setUp(self):
        self.text = src("acustic/ui/lanes.py")

    def test_narrow_header(self):
        self.assertIn("HEADER_W = 170", self.text)

    def test_selection_and_seek_signals(self):
        self.assertIn("selectionRequested = Signal(float, float)", self.text)
        self.assertIn("seekRequested = Signal(float)", self.text)

    def test_no_hover_tooltip(self):
        self.assertNotIn("QToolTip.showText", self.text)

    def test_number_badges(self):
        self.assertIn("str(index + 1)", self.text)


if __name__ == "__main__":
    unittest.main()

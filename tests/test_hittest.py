# -*- coding: utf-8 -*-
import unittest
from acustic.ui.hittest import pick_mark, resolve_double, menu_actions


class TestPick(unittest.TestCase):
    def test_active_preferred_on_equal_span(self):
        marks = [{"id": "a", "onset": 0, "offset": 2, "active": False},
                 {"id": "b", "onset": 1, "offset": 3, "active": True}]
        self.assertEqual(pick_mark(marks, 1.5), "b")

    def test_nested_child_wins(self):
        marks = [{"id": "parent", "onset": 0.0, "offset": 8.0, "active": True},
                 {"id": "child", "onset": 3.0, "offset": 3.5, "active": False}]
        self.assertEqual(pick_mark(marks, 3.2), "child")

    def test_miss(self):
        self.assertEqual(pick_mark([{"id": "a", "onset": 0, "offset": 1}], 5), "")


class TestDouble(unittest.TestCase):
    def test_double_on_mark_plays(self):
        big = {"id": "big", "onset": 0.0, "offset": 8.0}
        d = resolve_double((0, 0), (0, 0), 4.0, big, [big], 8.0)
        self.assertEqual(d["kind"], "play")
        self.assertEqual(d["mark_id"], "big")
        self.assertEqual((d["onset"], d["offset"]), (0.0, 8.0))

    def test_double_on_nested_plays_nested(self):
        marks = [{"id": "parent", "onset": 0.0, "offset": 8.0},
                 {"id": "child", "onset": 3.0, "offset": 3.4}]
        d = resolve_double((0, 0), (0, 0), 3.2, None, marks, 8.0)
        self.assertEqual(d["mark_id"], "child")

    def test_focused_plays(self):
        focused = {"id": "f", "onset": 1.0, "offset": 6.0}
        d = resolve_double((0, 0), (0, 0), 3.0, focused, [], 10)
        self.assertEqual(d["kind"], "play")
        self.assertEqual(d["mark_id"], "f")

    def test_selection_creates_when_no_mark(self):
        d = resolve_double((1.0, 2.0), (0, 0), 1.5, None, [], 10)
        self.assertEqual(d["kind"], "assign")
        self.assertEqual((d["onset"], d["offset"]), (1.0, 2.0))

    def test_empty_creates_fallback(self):
        d = resolve_double((0, 0), (0, 0), 5.0, None, [], 10, fallback=0.25)
        self.assertEqual(d["kind"], "assign")
        self.assertAlmostEqual(d["offset"] - d["onset"], 0.5)

    def test_tiny_duration_still_valid(self):
        d = resolve_double((0, 0), (0, 0), 0.005, None, [], 0.02)
        self.assertGreaterEqual(d["offset"] - d["onset"], 0.01)


class TestMenu(unittest.TestCase):
    def test_mark_menu(self):
        keys = menu_actions(False, "m1", False, True)
        self.assertEqual(keys[0], "play_mark")
        self.assertIn("select_mark", keys)
        self.assertIn("delete", keys)
        self.assertIn("create_here", keys)

    def test_selection_menu(self):
        keys = menu_actions(True, "", False, True)
        self.assertIn("create_selection", keys)
        self.assertIn("play_selection", keys)
        self.assertIn("clear_selection", keys)
        self.assertNotIn("play_mark", keys)

    def test_clipboard_adds_paste(self):
        self.assertIn("paste", menu_actions(False, "", True, True))
        self.assertNotIn("paste", menu_actions(False, "", False, True))

    def test_no_audio_no_play_here(self):
        self.assertNotIn("play_here", menu_actions(False, "", False, False))

    def test_no_edge_separators(self):
        for args in ((False, "", False, True), (True, "m", True, True)):
            keys = menu_actions(*args)
            self.assertNotEqual(keys[0], "separator")
            self.assertNotEqual(keys[-1], "separator")
            self.assertNotIn(("separator", "separator"),
                             list(zip(keys, keys[1:])))


if __name__ == "__main__":
    unittest.main()

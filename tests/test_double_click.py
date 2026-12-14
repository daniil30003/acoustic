# -*- coding: utf-8 -*-
"""Двойной клик использует выделение, которое было до первого нажатия."""

import unittest

from acustic.ui.hittest import resolve_double, pick_mark


MARKS = [
    {"id": "m1", "onset": 1.0, "offset": 2.0, "active": False},
    {"id": "m2", "onset": 1.5, "offset": 2.5, "active": True},
]


class TestDoubleClick(unittest.TestCase):
    def test_press_selection_survives_collapsed_current(self):
        decision = resolve_double((0.4, 1.8), (1.1, 1.1), 1.1, None, [], 8.0)
        self.assertEqual(decision["kind"], "assign")
        self.assertAlmostEqual(decision["onset"], 0.4)
        self.assertAlmostEqual(decision["offset"], 1.8)

    def test_current_selection_used_when_press_empty(self):
        decision = resolve_double((0.0, 0.0), (2.0, 3.0), 2.5, None, [], 8.0)
        self.assertEqual(decision["kind"], "assign")
        self.assertAlmostEqual(decision["offset"], 3.0)

    def test_click_outside_selection_does_not_assign_it(self):
        decision = resolve_double((0.4, 1.8), (5.0, 5.0), 5.0, None, [], 8.0)
        self.assertEqual(decision["kind"], "assign")
        self.assertAlmostEqual(decision["onset"], 4.75)
        self.assertAlmostEqual(decision["offset"], 5.25)

    def test_focused_clip_double_click_focuses(self):
        focused = {"id": "f1", "onset": 3.0, "offset": 4.0}
        decision = resolve_double((0.0, 0.0), (3.5, 3.5), 3.5, focused, [], 8.0)
        self.assertEqual(decision["kind"], "focus")
        self.assertEqual(decision["mark_id"], "f1")

    def test_existing_mark_focuses(self):
        decision = resolve_double((0.0, 0.0), (1.6, 1.6), 1.6, None, MARKS, 8.0)
        self.assertEqual(decision["kind"], "focus")
        self.assertEqual(decision["mark_id"], "m2")

    def test_empty_space_creates_clamped_window(self):
        decision = resolve_double((0.0, 0.0), (0.05, 0.05), 0.05, None, [], 8.0)
        self.assertEqual(decision["kind"], "assign")
        self.assertAlmostEqual(decision["onset"], 0.0)
        self.assertAlmostEqual(decision["offset"], 0.30)

    def test_pick_mark_prefers_active(self):
        self.assertEqual(pick_mark(MARKS, 1.6), "m2")
        self.assertEqual(pick_mark(MARKS, 1.2), "m1")
        self.assertEqual(pick_mark(MARKS, 5.0), "")


if __name__ == "__main__":
    unittest.main()

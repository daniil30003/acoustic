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

    def test_double_click_on_focused_plays(self):
        from acustic.ui.hittest import resolve_double
        focused = {"id": "big", "onset": 0.0, "offset": 8.0}
        decision = resolve_double((0.0, 0.0), (0.0, 0.0), 4.0, focused, [focused], 8.0)
        self.assertEqual(decision["kind"], "play")
        self.assertEqual(decision["mark_id"], "big")

    def test_double_click_on_existing_plays(self):
        from acustic.ui.hittest import resolve_double
        marks = [{"id": "m", "onset": 1.0, "offset": 6.0}]
        decision = resolve_double((0.0, 0.0), (0.0, 0.0), 3.0, None, marks, 10.0)
        self.assertEqual(decision["kind"], "play")
        self.assertEqual(decision["mark_id"], "m")
        self.assertEqual((decision["onset"], decision["offset"]), (1.0, 6.0))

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

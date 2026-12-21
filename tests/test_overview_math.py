# -*- coding: utf-8 -*-
import unittest
from acustic.ui.overview import clamp_view


class TestClampView(unittest.TestCase):
    def test_inside(self):
        start, span = clamp_view(2.0, 3.0, 10.0)
        self.assertAlmostEqual(start, 2.0)
        self.assertAlmostEqual(span, 3.0)

    def test_clamped_right(self):
        start, _ = clamp_view(9.0, 3.0, 10.0)
        self.assertAlmostEqual(start, 7.0)

    def test_clamped_left(self):
        start, _ = clamp_view(-5.0, 3.0, 10.0)
        self.assertAlmostEqual(start, 0.0)

    def test_span_not_bigger_than_file(self):
        start, span = clamp_view(1.0, 50.0, 10.0)
        self.assertAlmostEqual(span, 10.0)
        self.assertAlmostEqual(start, 0.0)

    def test_empty_duration(self):
        start, span = clamp_view(1.0, 2.0, 0.0)
        self.assertAlmostEqual(start, 0.0)
        self.assertGreater(span, 0.0)


if __name__ == "__main__":
    unittest.main()

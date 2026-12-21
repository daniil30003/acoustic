# -*- coding: utf-8 -*-
import unittest
from acustic.ui import palette


class TestPalette(unittest.TestCase):
    def test_key_parity(self):
        self.assertEqual(set(palette.LIGHT), set(palette.DARK))

    def test_on_color(self):
        self.assertEqual(palette.on_color("#ffffff"), "#0d1117")
        self.assertEqual(palette.on_color("#000000"), "#ffffff")

    def test_class_color_empty_is_muted(self):
        self.assertEqual(palette.class_color("", "light"), palette.LIGHT["muted"])

    def test_class_color_deterministic(self):
        a = palette.class_color("weapon", "dark")
        b = palette.class_color("weapon", "dark")
        self.assertEqual(a, b)
        self.assertIn(a, palette.DARK["classes"])

    def test_qss_substitutes(self):
        qss = palette.qss("dark")
        self.assertNotIn("$", qss)
        self.assertIn(palette.DARK["bg"], qss)


if __name__ == "__main__":
    unittest.main()

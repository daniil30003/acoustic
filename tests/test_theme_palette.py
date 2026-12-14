# -*- coding: utf-8 -*-
"""Темы: одинаковый набор токенов, валидный QSS, читаемый текст поверх цвета."""

import unittest

from acustic.ui import palette


class TestPalette(unittest.TestCase):
    def test_same_keys(self):
        self.assertEqual(set(palette.LIGHT), set(palette.DARK))

    def test_qss_substituted(self):
        for name in ("light", "dark"):
            text = palette.qss(name)
            self.assertNotIn("$", text)
            self.assertIn("QScrollBar::handle:vertical", text)
            self.assertIn(palette.tokens(name)["accent"], text)

    def test_class_colors_differ_between_themes(self):
        light = palette.class_color("weapon", "light")
        dark = palette.class_color("weapon", "dark")
        self.assertNotEqual(light, dark)
        self.assertEqual(light, palette.class_color("weapon", "light"))

    def test_class_color_stable_for_same_id(self):
        self.assertEqual(palette.class_color("violin", "dark"),
                         palette.class_color("violin", "dark"))

    def test_on_color_contrast(self):
        self.assertEqual(palette.on_color("#ffb020"), "#0d1117")
        self.assertEqual(palette.on_color("#1f6feb"), "#ffffff")
        self.assertEqual(palette.on_color("#ffffff"), "#0d1117")
        self.assertEqual(palette.on_color("#0f1319"), "#ffffff")

    def test_dark_surfaces_are_dark(self):
        dark = palette.tokens("dark")
        for key in ("bg", "surface", "plot_bg"):
            value = dark[key].lstrip("#")
            mean = sum(int(value[i:i + 2], 16) for i in (0, 2, 4)) / 3.0
            self.assertLess(mean, 60)


if __name__ == "__main__":
    unittest.main()

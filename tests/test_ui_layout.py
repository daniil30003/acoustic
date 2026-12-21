# -*- coding: utf-8 -*-
"""Раскладка: подсказки нет, тема иконкой сверху, звук в рабочих вкладках."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def src(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class TestLayout(unittest.TestCase):
    def test_tree_hint_removed(self):
        self.assertNotIn("self.hint", src("acustic/ui/tree.py"))

    def test_theme_in_corner(self):
        text = src("acustic/ui/main_window.py")
        self.assertIn("setCornerWidget", text)
        self.assertIn("_theme_icon", text)

    def test_statusbar_has_no_volume(self):
        self.assertNotIn("addPermanentWidget(self.volume_slider)",
                         src("acustic/ui/main_window.py"))

    def test_volume_widget_exists(self):
        self.assertTrue((ROOT / "acustic" / "ui" / "volume.py").is_file())
        self.assertIn("VolumeControl(self.player)", src("acustic/ui/marking.py"))
        self.assertIn("VolumeControl()", src("acustic/ui/synth.py"))

    def test_tree_wording(self):
        text = src("acustic/ui/tree.py")
        self.assertNotIn("Удалить представителя", text)
        self.assertNotIn("Без класса", text)


if __name__ == "__main__":
    unittest.main()

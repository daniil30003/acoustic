# -*- coding: utf-8 -*-
"""Страж: в методах не должно быть осиротевших строк из удалённых методов."""
import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "acustic" / "ui" / "main_window.py"


def method_node(name):
    tree = ast.parse(SRC.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    return None


class TestMainWindowIntegrity(unittest.TestCase):
    def test_tab_changed_has_no_foreign_names(self):
        node = method_node("_on_tab_changed")
        self.assertIsNotNone(node)
        names = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
        self.assertNotIn("checked", names)
        self.assertNotIn("value", names)

    def test_no_removed_statusbar_widgets(self):
        text = SRC.read_text(encoding="utf-8")
        self.assertNotIn("sound_button", text)
        self.assertNotIn("volume_slider", text)

    def test_no_dead_handlers(self):
        text = SRC.read_text(encoding="utf-8")
        self.assertNotIn("def _on_mute_toggled", text)
        self.assertNotIn("def _on_volume_changed", text)


if __name__ == "__main__":
    unittest.main()

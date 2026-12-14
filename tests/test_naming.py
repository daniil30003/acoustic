# -*- coding: utf-8 -*-
"""Идентификаторы из русских названий читаемы и уникальны."""

import unittest

from acustic.model.naming import slugify


class TestNaming(unittest.TestCase):
    def test_translit(self):
        self.assertEqual(slugify("Птицы"), "ptitsy")
        self.assertEqual(slugify("Мужской голос"), "muzhskoy_golos")
        self.assertEqual(slugify("АК-102"), "ak-102")

    def test_ascii_unchanged(self):
        self.assertEqual(slugify("S-0001"), "s-0001")
        self.assertEqual(slugify("esc"), "esc")

    def test_unique(self):
        self.assertEqual(slugify("Птицы", {"ptitsy"}), "ptitsy_2")
        self.assertEqual(slugify("Птицы", {"ptitsy", "ptitsy_2"}), "ptitsy_3")

    def test_fallback(self):
        self.assertEqual(slugify("???", fallback="rep"), "rep")
        self.assertEqual(slugify("", fallback="node"), "node")


if __name__ == "__main__":
    unittest.main()

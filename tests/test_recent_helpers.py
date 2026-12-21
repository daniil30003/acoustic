# -*- coding: utf-8 -*-
"""Helpers recent_name / recent_path: совместимость с обоими форматами."""
import os
import unittest

from acustic.app_settings import recent_name, recent_path


class TestRecentHelpers(unittest.TestCase):
    def test_name_from_dict(self):
        self.assertEqual(
            recent_name({"name": "Мой проект", "path": "/x/y/z"}),
            "Мой проект",
        )

    def test_name_from_dict_empty_name(self):
        # name пустой -> fallback на Path(path).name
        self.assertEqual(
            recent_name({"name": "", "path": os.path.join("x", "y", "Проект1")}),
            "Проект1",
        )

    def test_name_from_dict_no_name_key(self):
        self.assertEqual(
            recent_name({"path": os.path.join("x", "y", "Проект1")}),
            "Проект1",
        )

    def test_name_from_string(self):
        self.assertEqual(
            recent_name(os.path.join("x", "y", "Проект1")),
            "Проект1",
        )

    def test_path_from_dict(self):
        self.assertEqual(
            recent_path({"name": "Мой", "path": "/x/y/z"}),
            "/x/y/z",
        )

    def test_path_from_string(self):
        self.assertEqual(recent_path("/x/y/z"), "/x/y/z")

    def test_name_has_no_directory_separators(self):
        # главная цель: имя, показываемое в UI, не содержит абсолютного пути
        for entry in (
            os.path.join("C:", "Users", "danii", "project1"),
            os.path.join("home", "user", "project1"),
            {"name": "project1", "path": "/very/long/absolute/path/project1"},
        ):
            name = recent_name(entry)
            self.assertNotIn("/", name)
            self.assertNotIn("\\", name)


if __name__ == "__main__":
    unittest.main()

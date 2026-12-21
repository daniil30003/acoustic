# -*- coding: utf-8 -*-
"""Недавние проекты: новый формат, миграция, отсутствие путей в UI."""
import os
import unittest
from pathlib import Path

from acustic import app_settings
from acustic.app_settings import (
    recent_name, recent_path, push_recent, _migrate_recent,
)


class TestMigration(unittest.TestCase):
    def test_string_entries_become_dicts(self):
        new = _migrate_recent(["/a/b/proj1", "/c/proj2"])
        self.assertEqual(len(new), 2)
        self.assertEqual(new[0]["name"], "proj1")
        self.assertEqual(new[0]["path"], "/a/b/proj1")
        self.assertEqual(new[1]["name"], "proj2")

    def test_dict_entries_kept(self):
        old = [{"name": "Мой", "path": "/x/y/z"}]
        self.assertEqual(_migrate_recent(old), old)

    def test_empty_and_none(self):
        self.assertEqual(_migrate_recent(None), [])
        self.assertEqual(_migrate_recent([]), [])
        self.assertEqual(_migrate_recent([""]), [])
        self.assertEqual(_migrate_recent(["", None]), [])

    def test_invalid_entries_skipped(self):
        new = _migrate_recent([42, {"no_path": True}, {"path": ""}, "ok/path"])
        self.assertEqual(len(new), 1)
        self.assertEqual(new[0]["name"], "path")


class TestPushRecent(unittest.TestCase):
    def test_stores_dict(self):
        s = {}
        push_recent(s, "/very/long/abs/path/proj")
        entry = s["recent_projects"][0]
        self.assertIsInstance(entry, dict)
        self.assertEqual(entry["name"], "proj")
        self.assertEqual(entry["path"], "/very/long/abs/path/proj")

    def test_dedup_by_path(self):
        s = {"recent_projects": []}
        push_recent(s, "/a/proj")
        push_recent(s, "/a/proj")
        self.assertEqual(len(s["recent_projects"]), 1)

    def test_dedup_against_old_string_format(self):
        s = {"recent_projects": ["/a/proj"]}
        push_recent(s, "/a/proj")
        self.assertEqual(len(s["recent_projects"]), 1)
        self.assertIsInstance(s["recent_projects"][0], dict)

    def test_limit_respected(self):
        s = {"recent_projects": []}
        for i in range(20):
            push_recent(s, "/p/{}".format(i))
        self.assertEqual(len(s["recent_projects"]), app_settings.RECENT_LIMIT)

    def test_last_project_and_dir_still_set(self):
        s = {}
        p = os.path.join("a", "b", "proj")
        push_recent(s, p)
        self.assertEqual(s["last_project"], p)
        self.assertEqual(s["last_dir"], os.path.dirname(p))


class TestUiNoPathLeak(unittest.TestCase):
    def test_rebuild_recent_uses_name(self):
        src = (Path(__file__).resolve().parent.parent /
               "acustic" / "ui" / "main_window.py").read_text(encoding="utf-8")
        # в _rebuild_recent не должно быть склейки name + "  —  " + path
        self.assertNotIn('Path(folder).name + "  —  " + folder', src)
        # и должен использоваться recent_name
        self.assertIn("recent_name(", src)

    def test_no_absolute_path_in_status(self):
        src = (Path(__file__).resolve().parent.parent /
               "acustic" / "ui" / "main_window.py").read_text(encoding="utf-8")
        self.assertNotIn('"Проект открыт: " + str(folder)', src)
        self.assertNotIn('"Открыт прошлый проект: " + folder', src)


if __name__ == "__main__":
    unittest.main()

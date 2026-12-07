# -*- coding: utf-8 -*-
import tempfile
import unittest
from pathlib import Path

from acustic.model import json_store
from acustic.model.schema import demo_project
from acustic.model.project import ProjectController


class TestJsonStore(unittest.TestCase):
    def test_init_and_save_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "proj"
            json_store.init_folder(folder)
            self.assertTrue((folder / "assets").is_dir())
            self.assertTrue((folder / "exports").is_dir())

            p = demo_project()
            json_store.save(folder, p)
            self.assertTrue(json_store.is_project_folder(folder))
            q = json_store.load(folder)
            self.assertEqual(len(q.representatives), len(p.representatives))
            self.assertEqual(len(q.classes), len(p.classes))
            self.assertEqual(q.recordings, [])
            self.assertEqual(q.markings, [])

    def test_backup_created(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "proj"
            p = demo_project()
            json_store.save(folder, p)
            p.name = "Изменённый"
            json_store.save(folder, p)
            backups = list((folder / "backups").glob("project_*.json"))
            self.assertGreaterEqual(len(backups), 1)

    def test_load_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(json_store.StoreError):
                json_store.load(tmp)

    def test_controller_create_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "proj"
            c = ProjectController()
            c.create(folder, name="Тест", demo=True)
            self.assertTrue(c.is_open)
            c.close()
            self.assertFalse(c.is_open)
            c.open(folder)
            self.assertEqual(c.project.name, "Тест")
            self.assertEqual(len(c.project.representatives), 6)

    def test_controller_rejects_existing(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "proj"
            c = ProjectController()
            c.create(folder, demo=False)
            with self.assertRaises(json_store.StoreError):
                c.create(folder, demo=False)


if __name__ == "__main__":
    unittest.main()

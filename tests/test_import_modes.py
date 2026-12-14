# -*- coding: utf-8 -*-
"""Импорт по ссылке и повторный импорт без дублей."""

import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from acustic.model.project import ProjectController
from acustic.io import sidecar


def make_wav(path, seconds=0.4, rate=16000):
    frames = int(seconds * rate)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes((np.sin(np.linspace(0, 120, frames)) * 6000).astype("<i2").tobytes())


class TestImportModes(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.dataset = self.root / "dataset" / "class_a"
        make_wav(self.dataset / "one.wav")
        make_wav(self.dataset / "two.wav")
        self.controller = ProjectController()
        self.controller.create(self.root / "proj", demo=True)

    def tearDown(self):
        self._tmp.cleanup()

    def test_reference_import_keeps_file_in_place(self):
        rec = self.controller.add_recording_from_file(self.dataset / "one.wav", copy=False)
        resolved = self.controller.resolve_recording_path(rec)
        self.assertTrue(resolved.is_file())
        self.assertEqual(resolved.resolve(), (self.dataset / "one.wav").resolve())
        self.assertFalse((self.controller.folder / "assets" / "one.wav").exists())
        collection = self.controller.project.find_collection(rec.collection_id)
        self.assertIsNotNone(collection)
        self.assertEqual(self.controller.collection_root(collection).resolve(),
                         self.dataset.resolve())

    def test_sidecar_written_next_to_source(self):
        rec = self.controller.add_recording_from_file(self.dataset / "one.wav", copy=False)
        rep = self.controller.project.representatives[0]
        self.controller.add_marking(rec.id, rep.id, 0.05, 0.2)
        sidecar.sync_all(self.controller)
        work = self.dataset / "one.txt"
        self.assertTrue(work.is_file())
        self.assertFalse((self.dataset / "one.csv").is_file())
        self.assertIn("\t", work.read_text(encoding="utf-8-sig"))

    def test_copy_import_duplicates_into_assets(self):
        rec = self.controller.add_recording_from_file(self.dataset / "two.wav", copy=True)
        self.assertFalse(Path(rec.file).is_absolute())
        self.assertTrue((self.controller.folder / rec.file).is_file())

    def test_repeat_import_skips_same_file(self):
        first = self.controller.add_recording_from_file(self.dataset / "one.wav", copy=False)
        again = self.controller.add_recording_from_file(self.dataset / "one.wav", copy=False)
        self.assertIsNone(again)
        self.assertEqual(len(self.controller.project.recordings), 1)
        self.assertEqual(first.id, self.controller.project.recordings[0].id)


if __name__ == "__main__":
    unittest.main()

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

    def test_annotations_in_project_not_source(self):
        import tempfile, wave
        from pathlib import Path
        import numpy as np
        from acustic.model.project import ProjectController
        from acustic.io import annotations, sidecar
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            src = root / "data" / "rec.wav"
            src.parent.mkdir(parents=True, exist_ok=True)
            with wave.open(str(src), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(8000)
                wf.writeframes(np.zeros(8000, dtype="<i2").tobytes())
            c = ProjectController()
            c.create(root / "proj", demo=True)
            rec = c.add_recording_from_file(src, copy=False)
            rep = c.project.representatives[0]
            c.add_marking(rec.id, rep.id, 0.1, 0.5)
            sidecar.sync_all(c)
            self.assertFalse(src.with_suffix(".txt").exists())
            self.assertTrue(annotations.annotation_path(c, rec).is_file())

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

# -*- coding: utf-8 -*-
"""Рабочая разметка в проекте, источник не трогается, откат работает."""
import csv
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from acustic.io import annotations, originals
from acustic.model.project import ProjectController


def make_wav(path, seconds=2.0, rate=8000):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes((np.sin(np.linspace(0, 200, int(seconds * rate))) * 6000
                        ).astype("<i2").tobytes())


class TestAnnotations(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.src = root / "data" / "Birds_01.wav"
        make_wav(self.src)
        (self.src.with_suffix(".csv")).write_text(
            'class,start,end\n"Birds",0.1,0.9\n"Bells",1.0,1.5\n', encoding="utf-8")
        self.controller = ProjectController()
        self.controller.create(root / "proj", demo=False)
        self.controller.add_class("birds", "Birds")
        self.controller.add_representative("Birds", "birds")
        self.controller.add_representative("Bells", "birds")
        self.rec = self.controller.add_recording_from_file(self.src, copy=False)

    def tearDown(self):
        self._tmp.cleanup()

    def test_parse_minimal(self):
        rows = annotations.parse_csv('class,start,end\n"Birds",0.1,0.9\n')
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["label"], "Birds")

    def test_save_writes_project_csv_not_source(self):
        self.controller.add_marking(self.rec.id,
                                    self.controller.project.representatives[0].id, 0.2, 0.8)
        path = annotations.save(self.controller, self.rec)
        self.assertTrue(path.is_file())
        self.assertEqual(path.parent.name, "annotations")
        self.assertFalse(self.src.with_suffix(".txt").exists())
        rows = list(csv.reader(path.read_text(encoding="utf-8").splitlines()))
        self.assertEqual(rows[0], ["class", "start", "end"])

    def test_roundtrip(self):
        rep = self.controller.project.representatives[0].id
        self.controller.add_marking(self.rec.id, rep, 0.2, 0.8)
        annotations.save(self.controller, self.rec)
        self.controller.project.markings = []
        added = annotations.load(self.controller, self.rec)
        self.assertEqual(added, 1)
        self.assertEqual(self.controller.project.markings[0].representative_id, rep)

    def test_rollback_to_original(self):
        from acustic.io import sidecar
        sidecar.import_sidecar(self.controller, self.rec)
        self.assertTrue(originals.has_original(self.controller, self.rec))
        self.controller.clear_markings(self.rec.id)
        stats = self.controller.revert_to_original(self.rec.id)
        self.assertEqual(stats["added"], 2)


if __name__ == "__main__":
    unittest.main()

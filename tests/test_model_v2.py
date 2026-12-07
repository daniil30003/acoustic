# -*- coding: utf-8 -*-
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from acustic.model.project import ProjectController
from acustic.model.schema import Project


def make_wav(path, seconds=0.4, rate=16000):
    frames = int(seconds * rate)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes((np.sin(np.linspace(0, 120, frames)) * 8000).astype("<i2").tobytes())


class TestModelV2(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.controller = ProjectController()
        self.controller.create(self.root / "proj", demo=True)

    def tearDown(self):
        self._tmp.cleanup()

    def test_demo_structure(self):
        p = self.controller.project
        self.assertEqual(len(p.classes), 3)
        self.assertEqual(len(p.representatives), 6)
        self.assertEqual(p.recordings, [])
        self.assertEqual(p.markings, [])

    def test_representative_crud(self):
        rep = self.controller.add_representative("ПКМ", "weapon")
        self.assertIsNotNone(self.controller.project.find_representative(rep.id))
        self.controller.update_representative(rep.id, name="ПКМ (модерн)", weight=2.0)
        self.assertEqual(self.controller.project.find_representative(rep.id).weight, 2.0)
        self.controller.delete_representatives([rep.id])
        self.assertIsNone(self.controller.project.find_representative(rep.id))

    def test_recording_and_marking(self):
        src = self.root / "rec.wav"
        make_wav(src)
        rec = self.controller.add_recording_from_file(src)
        rep = self.controller.project.representatives[0]
        mark = self.controller.add_marking(rec.id, rep.id, 0.05, 0.25)
        self.assertEqual(len(self.controller.project.markings_of(rec.id)), 1)
        self.controller.update_marking(mark.id, onset=0.1, offset=0.3)
        updated = self.controller.project.find_marking(mark.id)
        self.assertAlmostEqual(updated.onset, 0.1)
        self.controller.delete_markings([mark.id])
        self.assertEqual(self.controller.project.markings_of(rec.id), [])
        self.controller.delete_recordings([rec.id])
        self.assertIsNone(self.controller.project.find_recording(rec.id))

    def test_marking_clamped_to_duration(self):
        src = self.root / "rec2.wav"
        make_wav(src, seconds=0.4)
        rec = self.controller.add_recording_from_file(src)
        rep = self.controller.project.representatives[0]
        mark = self.controller.add_marking(rec.id, rep.id, 0.1, 99.0)
        self.assertLessEqual(mark.offset, 0.4 + 1e-6)

    def test_undo_restores_markings(self):
        src = self.root / "rec3.wav"
        make_wav(src)
        rec = self.controller.add_recording_from_file(src)
        rep = self.controller.project.representatives[0]
        self.controller.add_marking(rec.id, rep.id, 0.0, 0.2)
        before = len(self.controller.project.markings)
        self.controller.undo()
        self.assertEqual(len(self.controller.project.markings), before - 1)
        self.controller.redo()
        self.assertEqual(len(self.controller.project.markings), before)

    def test_migration_v1(self):
        old = {
            "version": 1,
            "name": "old",
            "classes": [{"id": "voice", "name": "Голоса"}],
            "instances": [{"id": "rec1", "file": "a.wav", "class_id": "voice",
                           "duration_s": 2.0, "sample_rate": 16000, "weight": 1.5}],
            "annotations": [{"id": "an1", "instance_id": "rec1", "label": "voice",
                             "onset": 0.1, "offset": 0.5, "confidence": 1.0,
                             "source": "manual", "note": ""}],
        }
        p = Project.from_dict(old)
        self.assertEqual(len(p.recordings), 1)
        self.assertEqual(len(p.representatives), 1)
        self.assertEqual(len(p.markings), 1)
        self.assertEqual(p.markings[0].recording_id, "rec1")
        self.assertEqual(p.representatives[0].class_id, "voice")


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
"""Перенос между источниками и дублирование на уровне модели."""

import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from acustic.model.project import ProjectController


def make_wav(path, seconds=3.0, rate=16000):
    frames = int(seconds * rate)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes((np.sin(np.linspace(0, 400, frames)) * 7000).astype("<i2").tobytes())


class TestGestures(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        src = root / "rec.wav"
        make_wav(src)
        self.controller = ProjectController()
        self.controller.create(root / "proj", demo=True)
        self.rec = self.controller.add_recording_from_file(src)
        self.a = self.controller.project.representatives[0]
        self.b = self.controller.project.representatives[1]

    def tearDown(self):
        self._tmp.cleanup()

    def of(self, rep):
        return [m for m in self.controller.project.markings_of(self.rec.id)
                if m.representative_id == rep.id]

    def test_move_between_sources(self):
        mark = self.controller.add_marking(self.rec.id, self.a.id, 0.2, 0.6)
        self.controller.update_marking(mark.id, representative_id=self.b.id)
        self.assertEqual(self.of(self.a), [])
        self.assertEqual(len(self.of(self.b)), 1)
        self.assertEqual(self.of(self.b)[0].id, mark.id)

    def test_move_merges_on_target(self):
        self.controller.add_marking(self.rec.id, self.b.id, 0.5, 1.0)
        mark = self.controller.add_marking(self.rec.id, self.a.id, 0.2, 0.6)
        self.controller.update_marking(mark.id, representative_id=self.b.id)
        items = self.of(self.b)
        self.assertEqual(len(items), 1)
        self.assertAlmostEqual(items[0].onset, 0.2)
        self.assertAlmostEqual(items[0].offset, 1.0)

    def test_duplicate_with_gap_stays_separate(self):
        mark = self.controller.add_marking(self.rec.id, self.a.id, 0.2, 0.6)
        self.controller.add_marking(self.rec.id, self.a.id, 0.65, 1.05,
                                    confidence=mark.confidence, note=mark.note)
        self.assertEqual(len(self.of(self.a)), 2)

    def test_copy_to_other_source(self):
        mark = self.controller.add_marking(self.rec.id, self.a.id, 0.2, 0.6)
        self.controller.add_marking(self.rec.id, self.b.id, mark.onset, mark.offset)
        self.assertEqual(len(self.of(self.a)), 1)
        self.assertEqual(len(self.of(self.b)), 1)

    def test_undo_after_move(self):
        mark = self.controller.add_marking(self.rec.id, self.a.id, 0.2, 0.6)
        self.controller.update_marking(mark.id, representative_id=self.b.id)
        self.controller.undo()
        self.assertEqual(len(self.of(self.a)), 1)
        self.assertEqual(self.of(self.b), [])


if __name__ == "__main__":
    unittest.main()

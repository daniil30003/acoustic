# -*- coding: utf-8 -*-
"""Пересечения внутри одного источника срастаются."""

import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from acustic.model.project import ProjectController


def make_wav(path, seconds=2.0, rate=16000):
    frames = int(seconds * rate)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes((np.sin(np.linspace(0, 300, frames)) * 7000).astype("<i2").tobytes())


class TestMerge(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        src = root / "rec.wav"
        make_wav(src)
        self.controller = ProjectController()
        self.controller.create(root / "proj", demo=True)
        self.rec = self.controller.add_recording_from_file(src)
        self.rep_a = self.controller.project.representatives[0]
        self.rep_b = self.controller.project.representatives[1]

    def tearDown(self):
        self._tmp.cleanup()

    def marks(self, rep):
        return [m for m in self.controller.project.markings_of(self.rec.id)
                if m.representative_id == rep.id]

    def test_overlap_merges_on_create(self):
        self.controller.add_marking(self.rec.id, self.rep_a.id, 0.2, 0.6)
        self.controller.add_marking(self.rec.id, self.rep_a.id, 0.5, 1.0)
        items = self.marks(self.rep_a)
        self.assertEqual(len(items), 1)
        self.assertAlmostEqual(items[0].onset, 0.2)
        self.assertAlmostEqual(items[0].offset, 1.0)

    def test_touching_merges(self):
        self.controller.add_marking(self.rec.id, self.rep_a.id, 0.2, 0.6)
        self.controller.add_marking(self.rec.id, self.rep_a.id, 0.6, 1.0)
        self.assertEqual(len(self.marks(self.rep_a)), 1)

    def test_different_sources_do_not_merge(self):
        self.controller.add_marking(self.rec.id, self.rep_a.id, 0.2, 0.8)
        self.controller.add_marking(self.rec.id, self.rep_b.id, 0.3, 0.7)
        self.assertEqual(len(self.marks(self.rep_a)), 1)
        self.assertEqual(len(self.marks(self.rep_b)), 1)

    def test_move_merges_and_keeps_id(self):
        first = self.controller.add_marking(self.rec.id, self.rep_a.id, 0.1, 0.3)
        second = self.controller.add_marking(self.rec.id, self.rep_a.id, 0.8, 1.0)
        self.controller.update_marking(second.id, onset=0.25, offset=0.45)
        items = self.marks(self.rep_a)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].id, second.id)
        self.assertAlmostEqual(items[0].onset, 0.1)
        self.assertAlmostEqual(items[0].offset, 0.45)
        self.assertIsNone(self.controller.project.find_marking(first.id))

    def test_bulk_merges(self):
        self.controller.add_markings_bulk(self.rec.id, self.rep_a.id,
                                          [(0.1, 0.4), (0.35, 0.7), (1.0, 1.3)])
        items = self.marks(self.rep_a)
        self.assertEqual(len(items), 2)
        self.assertAlmostEqual(items[0].offset, 0.7)

    def test_undo_restores_before_merge(self):
        self.controller.add_marking(self.rec.id, self.rep_a.id, 0.2, 0.6)
        self.controller.add_marking(self.rec.id, self.rep_a.id, 0.5, 1.0)
        self.assertEqual(len(self.marks(self.rep_a)), 1)
        self.controller.undo()
        items = self.marks(self.rep_a)
        self.assertEqual(len(items), 1)
        self.assertAlmostEqual(items[0].offset, 0.6)


if __name__ == "__main__":
    unittest.main()

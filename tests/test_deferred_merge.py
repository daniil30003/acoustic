# -*- coding: utf-8 -*-
"""Отложенная склейка: в фокусе фрагменты живут раздельно, после снятия — срастаются."""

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


class TestDeferredMerge(unittest.TestCase):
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

    def test_no_merge_while_focused(self):
        self.controller.add_marking(self.rec.id, self.a.id, 0.2, 0.6, merge=False)
        self.controller.add_marking(self.rec.id, self.a.id, 0.5, 1.0, merge=False)
        self.assertEqual(len(self.of(self.a)), 2)

    def test_settle_merges(self):
        self.controller.add_marking(self.rec.id, self.a.id, 0.2, 0.6, merge=False)
        self.controller.add_marking(self.rec.id, self.a.id, 0.5, 1.0, merge=False)
        removed = self.controller.settle_markings(self.rec.id, self.a.id)
        self.assertEqual(removed, 1)
        items = self.of(self.a)
        self.assertEqual(len(items), 1)
        self.assertAlmostEqual(items[0].onset, 0.2)
        self.assertAlmostEqual(items[0].offset, 1.0)

    def test_settle_without_overlap_pushes_nothing(self):
        self.controller.add_marking(self.rec.id, self.a.id, 0.1, 0.3, merge=False)
        before = len(self.controller._undo)
        self.assertEqual(self.controller.settle_markings(self.rec.id, self.a.id), 0)
        self.assertEqual(len(self.controller._undo), before)

    def test_undo_after_settle(self):
        self.controller.add_marking(self.rec.id, self.a.id, 0.2, 0.6, merge=False)
        self.controller.add_marking(self.rec.id, self.a.id, 0.5, 1.0, merge=False)
        self.controller.settle_markings(self.rec.id, self.a.id)
        self.controller.undo()
        self.assertEqual(len(self.of(self.a)), 2)

    def test_duplicate_same_range_other_source(self):
        mark = self.controller.add_marking(self.rec.id, self.a.id, 0.4, 0.9, merge=False)
        self.controller.add_marking(self.rec.id, self.b.id, mark.onset, mark.offset, merge=False)
        self.assertEqual(len(self.of(self.a)), 1)
        self.assertEqual(len(self.of(self.b)), 1)
        self.controller.settle_markings(self.rec.id)
        self.assertEqual(len(self.of(self.a)), 1)
        self.assertEqual(len(self.of(self.b)), 1)

    def test_resize_without_merge_then_settle(self):
        first = self.controller.add_marking(self.rec.id, self.a.id, 0.1, 0.4, merge=False)
        second = self.controller.add_marking(self.rec.id, self.a.id, 0.8, 1.0, merge=False)
        self.controller.update_marking(second.id, merge=False, onset=0.35, offset=1.0)
        self.assertEqual(len(self.of(self.a)), 2)
        self.controller.settle_markings(self.rec.id, self.a.id)
        items = self.of(self.a)
        self.assertEqual(len(items), 1)
        self.assertAlmostEqual(items[0].onset, 0.1)
        self.assertAlmostEqual(items[0].offset, 1.0)
        self.assertIsNotNone(self.controller.project.find_marking(first.id))


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
"""Перетаскивание фрагмента внутрь большего того же класса склеивает их."""
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from acustic.model.project import ProjectController

ROOT = Path(__file__).resolve().parent.parent


def make_wav(path, seconds=5.0, rate=8000):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes((np.sin(np.linspace(0, 300, int(seconds * rate))) * 6000
                        ).astype("<i2").tobytes())


class TestDropMerge(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        src = root / "rec.wav"
        make_wav(src)
        self.c = ProjectController()
        self.c.create(root / "proj", demo=False)
        self.c.add_class("g", "Группа")
        self.rep = self.c.add_representative("Birds", "g")
        self.rec = self.c.add_recording_from_file(src, copy=False)
        self.big = self.c.add_marking(self.rec.id, self.rep.id, 0.2, 4.0, merge=False)
        self.small = self.c.add_marking(self.rec.id, self.rep.id, 4.2, 4.6, merge=False)

    def tearDown(self):
        self._tmp.cleanup()

    def test_drop_inside_merges_into_bigger(self):
        self.c.update_marking(self.small.id, merge=False, onset=1.0, offset=2.0)
        removed = self.c.settle_markings(self.rec.id, self.rep.id)
        self.assertEqual(removed, 1)
        marks = self.c.project.markings_of_representative(self.rep.id)
        self.assertEqual(len(marks), 1)
        self.assertAlmostEqual(marks[0].onset, 0.2)
        self.assertAlmostEqual(marks[0].offset, 4.0)

    def test_drop_overlapping_merges_to_union(self):
        self.c.update_marking(self.small.id, merge=False, onset=3.5, offset=4.5)
        removed = self.c.settle_markings(self.rec.id, self.rep.id)
        self.assertEqual(removed, 1)
        marks = self.c.project.markings_of_representative(self.rep.id)
        self.assertEqual(len(marks), 1)
        self.assertAlmostEqual(marks[0].offset, 4.5)

    def test_ui_settles_right_after_drop(self):
        text = (ROOT / "acustic" / "ui" / "marking.py").read_text(encoding="utf-8")
        start = text.index("def _on_mark_changed(")
        end = text.index("def _on_mark_copied(", start)
        self.assertIn("self._settle(", text[start:end])


if __name__ == "__main__":
    unittest.main()

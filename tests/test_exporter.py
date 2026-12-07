# -*- coding: utf-8 -*-
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path

import numpy as np

from acustic.io import exporter
from acustic.model.project import ProjectController


def make_wav(path, seconds=0.3, rate=16000):
    frames = int(seconds * rate)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes((np.sin(np.linspace(0, 90, frames)) * 7000).astype("<i2").tobytes())


class TestExporter(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        src = root / "src.wav"
        make_wav(src)
        self.controller = ProjectController()
        self.controller.create(root / "proj", demo=True)
        rep = self.controller.project.representatives[0]
        rec = self.controller.add_recording_from_file(src)
        self.controller.add_marking(rec.id, rep.id, 0.0, 0.2)

    def tearDown(self):
        self._tmp.cleanup()

    def test_readme_contains_name(self):
        text = exporter.readme_text(self.controller)
        self.assertIn(self.controller.project.name, text)
        self.assertIn("markings.csv", text)

    def test_sizes(self):
        sizes = exporter.component_sizes(self.controller, exporter.DEFAULT_SELECTION)
        self.assertGreater(sizes["representatives"], 0)
        self.assertGreater(sizes["markings"], 0)
        self.assertEqual(sizes["renders"], 0)

    def test_build_zip(self):
        target = Path(self._tmp.name) / "out.zip"
        path = exporter.build_zip(self.controller, exporter.DEFAULT_SELECTION, target)
        with zipfile.ZipFile(str(path)) as zf:
            names = set(zf.namelist())
            for expected in ("taxonomy.csv", "representatives.csv", "recordings.csv",
                             "markings.csv", "project.json", "README.txt"):
                self.assertIn(expected, names)
            self.assertIsNone(zf.testzip())

    def test_selection_respected(self):
        selection = dict(exporter.DEFAULT_SELECTION)
        selection["markings"] = False
        target = Path(self._tmp.name) / "out3.zip"
        exporter.build_zip(self.controller, selection, target)
        with zipfile.ZipFile(str(target)) as zf:
            self.assertNotIn("markings.csv", set(zf.namelist()))
            self.assertIn("recordings.csv", set(zf.namelist()))


if __name__ == "__main__":
    unittest.main()

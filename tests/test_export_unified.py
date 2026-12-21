# -*- coding: utf-8 -*-
"""Экспорт собирает рендеры из папок движков и кладёт индекс набора."""
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path

import numpy as np

from acustic.io import exporter
from acustic.model.project import ProjectController
from acustic.synth.wavwrite import write_wav


def make_wav(path, seconds=0.2, rate=8000):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes((np.sin(np.linspace(0, 90, int(seconds * rate))) * 7000
                        ).astype("<i2").tobytes())


class TestExportEngines(unittest.TestCase):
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
        for engine in ("pyroom", "ism_custom"):
            folder = exporter.renders_dir(self.controller) / engine
            write_wav(folder / "sc_0001.wav", [np.zeros(1600, dtype=np.float32)] * 4, 8000)
            write_wav(folder / "sc_0001_mic1.wav", [np.zeros(1600, dtype=np.float32)], 8000)
            (folder / "sc_0001.csv").write_text("t,class\n0,Birds\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def test_recursive_render_files(self):
        names = [n for n, _ in exporter.render_files(self.controller)]
        self.assertIn("renders/pyroom/sc_0001.wav", names)
        self.assertIn("renders/ism_custom/sc_0001.wav", names)
        self.assertIn("renders/ism_custom/sc_0001.csv", names)

    def test_scene_count_counts_engines(self):
        self.assertEqual(exporter.rendered_scene_count(self.controller), 2)

    def test_zip_contains_both_engines(self):
        target = Path(self._tmp.name) / "out.zip"
        exporter.build_zip(self.controller, exporter.DEFAULT_SELECTION, target)
        with zipfile.ZipFile(str(target)) as zf:
            names = set(zf.namelist())
        self.assertIn("renders/pyroom/sc_0001.wav", names)
        self.assertIn("renders/ism_custom/sc_0001.wav", names)
        self.assertIn("taxonomy.csv", names)
        self.assertIn("README.txt", names)


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
"""Реестр из трёх движков и рендер через контракт engine.ir."""

import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from acustic.model.project import ProjectController
from acustic.synth import registry, render


class FakeEngine:
    id = "fake"
    reason = ""

    def available(self):
        return True

    def describe(self):
        return "fake"

    def ir(self, room, source_path, mic_positions, sample_rate, params):
        out = []
        for index in range(len(mic_positions)):
            ir = np.zeros(64, dtype=np.float32)
            ir[0] = 1.0
            ir[8 + index] = 0.3
            out.append(ir)
        return out


def make_wav(path, seconds=2.0, rate=16000):
    frames = int(seconds * rate)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes((np.sin(np.linspace(0, 300, frames)) * 7000).astype("<i2").tobytes())


class TestRegistry(unittest.TestCase):
    def test_exactly_four_engines(self):
        self.assertEqual({e.id for e in registry.engines()}, {"pyroom", "gpurir", "ism_custom", "ism_custom_gpu"})

    def test_unavailable_has_reason(self):
        for engine in registry.engines():
            if not engine.available():
                self.assertTrue(engine.reason.strip())

    def test_first_available_consistent(self):
        first = registry.first_available()
        if first is not None:
            self.assertTrue(first.available())


class TestRenderContract(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        make_wav(root / "a.wav")
        self.controller = ProjectController()
        self.controller.create(root / "proj", demo=False)
        self.rec = self.controller.add_recording_from_file(root / "a.wav", copy=False)
        self.controller.add_class("cls", "Класс")
        self.rep = self.controller.add_representative("Звук", "cls")
        self.controller.add_marking(self.rec.id, self.rep.id, 0.2, 1.2)

    def tearDown(self):
        self._tmp.cleanup()

    def test_render_four_channels(self):
        scene = {
            "id": "sc_test", "classes": ["cls"], "split": "train",
            "room": {"id": "r", "cell": "c", "dims": [5.0, 4.0, 2.8], "reflect": 0.5,
                     "t60": 0.3, "motion": "static", "held_out": False},
            "sources": [{
                "representative_id": self.rep.id, "class_id": "cls",
                "recording_id": self.rec.id, "onset": 0.1, "offset": 1.0,
                "clip_onset": 0.2, "gain_db": 0.0,
                "path": [[2.5, 2.0, 1.4]], "position": [2.5, 2.0, 1.4],
                "motion": "static",
                "doa": {"azimuth": 0.0, "elevation": 0.0, "distance": 1.0},
                "split": "train",
            }],
            "duration": 2.0, "seed": 3, "snr": 20.0,
        }
        cfg = {"sample_rate": 8000, "ir_duration": 0.3, "mic_radius": 0.05,
               "motion_segments": 1, "noise_db": -60.0, "gain_db": -6.0,
               "engine_params": {"max_order": 1, "tail_density": 300}}
        result = render.SceneRenderer(self.controller, FakeEngine(), cfg).render(scene)
        self.assertEqual(len(result["channels"]), 4)
        self.assertEqual(result["sample_rate"], 8000)
        self.assertTrue(all(len(ch) == 2 * 8000 for ch in result["channels"]))
        self.assertTrue(any(float(np.max(np.abs(ch))) > 0 for ch in result["channels"]))

    def test_mic_positions_radius(self):
        mics = render.mic_positions([2.0, 2.0, 1.5], 0.05)
        self.assertEqual(len(mics), 4)
        for mic in mics:
            distance = np.linalg.norm(np.array(mic) - np.array([2.0, 2.0, 1.5]))
            self.assertAlmostEqual(distance, 0.05, places=6)


if __name__ == "__main__":
    unittest.main()

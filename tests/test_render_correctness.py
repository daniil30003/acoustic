# -*- coding: utf-8 -*-
"""Корректность рендера: ресемплинг, проброс параметров, reload, честный gpurir."""
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from acustic.model.project import ProjectController
from acustic.synth import registry, engines, render


def sine(freq, rate, seconds=1.0, amp=0.5):
    t = np.arange(int(rate * seconds)) / float(rate)
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def dominant(signal, rate):
    spec = np.abs(np.fft.rfft(signal * np.hanning(len(signal))))
    return np.fft.rfftfreq(len(signal), 1.0 / rate)[int(np.argmax(spec))]


def make_wav(path, data, rate):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes((data * 32767).astype("<i2").tobytes())


class CapturingEngine:
    id = "fake"
    reason = ""

    def __init__(self):
        self.calls = []

    def available(self):
        return True

    def describe(self):
        return "fake"

    def ir(self, room, source_path, mic_positions, sample_rate, params):
        self.calls.append({"path": [list(p) for p in source_path],
                           "params": dict(params), "sr": sample_rate})
        out = []
        for _ in mic_positions:
            ir = np.zeros(32, dtype=np.float32)
            ir[0] = 1.0
            out.append(ir)
        return out


class TestResample(unittest.TestCase):
    def test_down_preserves_pitch(self):
        clip = sine(440, 48000)
        out = render._resample(clip, 48000, 24000, 24000)
        self.assertAlmostEqual(dominant(out, 24000), 440, delta=3)

    def test_up_preserves_pitch(self):
        clip = sine(440, 16000)
        out = render._resample(clip, 16000, 24000, 24000)
        self.assertAlmostEqual(dominant(out, 24000), 440, delta=3)

    def test_same_rate_length(self):
        clip = sine(440, 24000, 0.5)
        out = render._resample(clip, 24000, 24000, 12000)
        self.assertEqual(len(out), 12000)


class TestRenderWiring(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        make_wav(root / "a.wav", sine(440, 48000), 48000)
        self.controller = ProjectController()
        self.controller.create(root / "proj", demo=False)
        self.rec = self.controller.add_recording_from_file(root / "a.wav", copy=False)
        self.controller.add_class("cls", "Класс")
        self.rep = self.controller.add_representative("Звук", "cls")
        self.controller.add_marking(self.rec.id, self.rep.id, 0.0, 1.0)

    def tearDown(self):
        self._tmp.cleanup()

    def _scene(self, path):
        return {
            "id": "sc", "classes": ["cls"], "split": "train",
            "room": {"id": "r", "cell": "c", "dims": [5.0, 4.0, 2.8], "reflect": 0.5,
                     "t60": 0.3, "motion": "linear", "held_out": False},
            "sources": [{"representative_id": self.rep.id, "class_id": "cls",
                         "recording_id": self.rec.id, "onset": 0.0, "offset": 1.0,
                         "clip_onset": 0.0, "gain_db": 0.0, "path": path,
                         "position": path[0], "motion": "linear",
                         "doa": {"azimuth": 0, "elevation": 0, "distance": 1},
                         "split": "train"}],
            "duration": 1.0, "seed": 1, "snr": 20.0,
        }

    def test_ir_duration_reaches_engine(self):
        eng = CapturingEngine()
        cfg = {"sample_rate": 24000, "ir_duration": 0.7, "motion_segments": 1,
               "noise_db": -120, "gain_db": 0, "engine_params": {"max_order": 2}}
        render.SceneRenderer(self.controller, eng, cfg).render(
            self._scene([[2.5, 2.0, 1.4]]))
        self.assertAlmostEqual(eng.calls[0]["params"]["rir_duration"], 0.7)

    def test_motion_segments_steps(self):
        path = [[1.0, 1.0, 1.0], [3.0, 3.0, 1.8]]
        cfg = {"sample_rate": 24000, "ir_duration": 0.5, "motion_segments": 3,
               "noise_db": -120, "gain_db": 0, "engine_params": {}}
        eng = CapturingEngine()
        render.SceneRenderer(self.controller, eng, cfg).render(self._scene(path))
        self.assertEqual(len(eng.calls), 3)
        cfg["motion_segments"] = 1
        eng2 = CapturingEngine()
        render.SceneRenderer(self.controller, eng2, cfg).render(self._scene(path))
        self.assertEqual(len(eng2.calls), 1)

    def test_render_pitch_end_to_end(self):
        cfg = {"sample_rate": 24000, "ir_duration": 0.5, "motion_segments": 1,
               "noise_db": -120, "gain_db": 0, "engine_params": {}}
        result = render.SceneRenderer(self.controller, CapturingEngine(), cfg).render(
            self._scene([[2.5, 2.0, 1.4]]))
        self.assertAlmostEqual(dominant(result["channels"][0], 24000), 440, delta=3)


class TestRegistryReload(unittest.TestCase):
    def test_reload_rescans(self):
        engines._DISCOVERED = ({}, {})
        result = registry.reload()
        self.assertEqual({e.id for e in result}, {"pyroom", "gpurir", "ism_custom", "ism_custom_gpu"})
        self.assertNotEqual(engines._DISCOVERED, ({}, {}))


class TestGpuRIRHonesty(unittest.TestCase):
    def test_available_matches_import(self):
        try:
            import gpuRIR  # noqa: F401
            present = True
        except Exception:
            present = False
        engine = registry.get("gpurir")
        self.assertEqual(bool(engine.available()), present)
        if not present:
            self.assertTrue(engine.reason.strip())


if __name__ == "__main__":
    unittest.main()

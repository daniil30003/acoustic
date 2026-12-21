# -*- coding: utf-8 -*-
"""SNR сцены реально управляет уровнем шума, шум свой на канал."""
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from acustic.model.project import ProjectController
from acustic.synth import render


class DeltaEngine:
    id = "delta"
    reason = ""

    def available(self):
        return True

    def describe(self):
        return "delta"

    def ir(self, room, source_path, mic_positions, sample_rate, params):
        out = []
        for _ in mic_positions:
            ir = np.zeros(8, dtype=np.float32)
            ir[0] = 1.0
            out.append(ir)
        return out


def make_wav(path, rate=16000, seconds=1.0):
    t = np.arange(int(rate * seconds)) / float(rate)
    data = (0.5 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes((data * 32767).astype("<i2").tobytes())


class TestSnr(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        make_wav(root / "a.wav")
        self.c = ProjectController()
        self.c.create(root / "proj", demo=False)
        self.rec = self.c.add_recording_from_file(root / "a.wav", copy=False)
        self.c.add_class("g", "Группа")
        self.rep = self.c.add_representative("Birds", "g")

    def tearDown(self):
        self._tmp.cleanup()

    def _render(self, snr):
        sc = {
            "id": "s", "duration": 1.0, "seed": 7, "snr": snr,
            "room": {"dims": [4.0, 4.0, 3.0]},
            "sources": [{"representative_id": self.rep.id, "recording_id": self.rec.id,
                         "onset": 0.0, "offset": 0.5, "clip_onset": 0.0, "gain_db": 0.0,
                         "path": [[2.0, 2.0, 1.5]], "position": [2.0, 2.0, 1.5]}],
        }
        cfg = {"sample_rate": 16000, "ir_duration": 0.3, "motion_segments": 1,
               "gain_db": 0.0, "engine_params": {}}
        return render.SceneRenderer(self.c, DeltaEngine(), cfg).render(sc)

    def test_higher_snr_quieter_tail(self):
        low = self._render(10.0)["channels"][0]
        high = self._render(30.0)["channels"][0]
        tail = slice(int(0.6 * 16000), 16000)
        rms_low = float(np.sqrt(np.mean(low[tail] ** 2)))
        rms_high = float(np.sqrt(np.mean(high[tail] ** 2)))
        self.assertGreater(rms_low, rms_high * 5)

    def test_noise_decorrelated_between_channels(self):
        chs = self._render(10.0)["channels"]
        tail = slice(int(0.6 * 16000), 16000)
        a, b = chs[0][tail], chs[1][tail]
        corr = float(np.corrcoef(a, b)[0, 1])
        self.assertLess(abs(corr), 0.2)


if __name__ == "__main__":
    unittest.main()

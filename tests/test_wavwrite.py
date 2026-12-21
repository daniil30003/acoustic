# -*- coding: utf-8 -*-
import tempfile
import unittest
import wave
from pathlib import Path
import numpy as np
from acustic.synth.wavwrite import write_wav
from acustic.audio.wavio import read_wav


class TestWavWrite(unittest.TestCase):
    def test_format_and_clipping(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "o.wav"
            ch = [np.array([2.0, -2.0, 0.5, -0.5], dtype=np.float32),
                  np.zeros(4, dtype=np.float32)]
            write_wav(path, ch, 8000)
            with wave.open(str(path), "rb") as wf:
                self.assertEqual(wf.getnchannels(), 2)
                self.assertEqual(wf.getsampwidth(), 2)
                self.assertEqual(wf.getframerate(), 8000)
                self.assertEqual(wf.getnframes(), 4)
                raw = wf.readframes(4)
            samples = np.frombuffer(raw, dtype="<i2")
            self.assertEqual(samples[0], 32767)
            self.assertEqual(samples[2], -32767)

    def test_readback_duration(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "o.wav"
            write_wav(path, [np.zeros(800, dtype=np.float32)], 8000)
            audio = read_wav(path)
            self.assertAlmostEqual(audio.duration, 0.1, places=3)


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
import tempfile
import unittest
import wave
from pathlib import Path

try:
    import numpy as np
    from acustic.audio.wavio import read_wav, WavReadError
    HAVE_NUMPY = True
except Exception:
    HAVE_NUMPY = False


def write_wav(path, frames, rate=16000, channels=1, width=2):
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(width)
        wf.setframerate(rate)
        wf.writeframes(frames)


@unittest.skipUnless(HAVE_NUMPY, "numpy не установлен")
class TestWavIo(unittest.TestCase):
    def test_read_mono_16bit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.wav"
            signal = (np.sin(np.linspace(0, 40, 16000)) * 12000).astype("<i2")
            write_wav(path, signal.tobytes())
            audio = read_wav(path)
            self.assertEqual(audio.sample_rate, 16000)
            self.assertEqual(audio.channels, 1)
            self.assertAlmostEqual(audio.duration, 1.0, places=3)
            self.assertGreater(float(np.max(np.abs(audio.data))), 0.1)

    def test_stereo_mixdown(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "s.wav"
            data = np.zeros((8000, 2), dtype="<i2")
            data[:, 0] = 10000
            data[:, 1] = -10000
            write_wav(path, data.tobytes(), channels=2)
            audio = read_wav(path)
            self.assertEqual(audio.channels, 2)
            self.assertEqual(audio.data.size, 8000)
            self.assertAlmostEqual(float(np.max(np.abs(audio.data))), 0.0, places=4)

    def test_24bit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "b.wav"
            raw = bytearray()
            for value in (0, 100000, -100000):
                v = value & 0xFFFFFF
                raw += bytes([v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF])
            write_wav(path, bytes(raw), width=3)
            audio = read_wav(path)
            self.assertEqual(audio.data.size, 3)
            self.assertGreater(audio.data[1], 0.0)
            self.assertLess(audio.data[2], 0.0)

    def test_slice(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.wav"
            write_wav(path, (np.zeros(16000, dtype="<i2")).tobytes())
            audio = read_wav(path)
            self.assertEqual(audio.slice(0.25, 0.75).size, 8000)
            self.assertEqual(audio.slice(0.8, 0.2).size, 0)

    def test_missing_file(self):
        with self.assertRaises(WavReadError):
            read_wav("no_such_file.wav")


if __name__ == "__main__":
    unittest.main()

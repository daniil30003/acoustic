# -*- coding: utf-8 -*-
import unittest

try:
    import numpy as np
    from acustic.audio.segment import energy_intervals
    HAVE_NUMPY = True
except Exception:
    HAVE_NUMPY = False


@unittest.skipUnless(HAVE_NUMPY, "numpy не установлен")
class TestSegment(unittest.TestCase):
    def test_two_bursts(self):
        rate = 16000
        data = np.zeros(rate * 2, dtype=np.float32)
        data[int(0.2 * rate):int(0.6 * rate)] = 0.8
        data[int(1.2 * rate):int(1.7 * rate)] = 0.7
        intervals = energy_intervals(data, rate, threshold=0.1, min_duration=0.1, min_gap=0.1)
        self.assertEqual(len(intervals), 2)
        self.assertAlmostEqual(intervals[0][0], 0.2, delta=0.05)
        self.assertAlmostEqual(intervals[1][1], 1.7, delta=0.05)

    def test_silence(self):
        self.assertEqual(energy_intervals(np.zeros(16000, dtype=np.float32), 16000), [])

    def test_gap_merge(self):
        rate = 16000
        data = np.zeros(rate, dtype=np.float32)
        data[1000:4000] = 0.9
        data[4300:8000] = 0.9
        intervals = energy_intervals(data, rate, threshold=0.1, min_duration=0.05, min_gap=0.2)
        self.assertEqual(len(intervals), 1)

    def test_min_duration_filters(self):
        rate = 16000
        data = np.zeros(rate, dtype=np.float32)
        data[1000:1200] = 0.9
        self.assertEqual(
            energy_intervals(data, rate, threshold=0.1, min_duration=0.2), [])


if __name__ == "__main__":
    unittest.main()

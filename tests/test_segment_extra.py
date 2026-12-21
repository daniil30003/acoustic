# -*- coding: utf-8 -*-
import unittest
import numpy as np
from acustic.audio.segment import energy_intervals


class TestSegment(unittest.TestCase):
    def test_two_bursts(self):
        sr = 8000
        data = np.zeros(sr * 2, dtype=np.float32)
        data[int(0.2 * sr):int(0.5 * sr)] = 0.8
        data[int(1.2 * sr):int(1.5 * sr)] = 0.8
        intervals = energy_intervals(data, sr, threshold=0.1, min_duration=0.1, min_gap=0.1)
        self.assertEqual(len(intervals), 2)

    def test_gap_merges(self):
        sr = 8000
        data = np.zeros(sr, dtype=np.float32)
        data[int(0.2 * sr):int(0.4 * sr)] = 0.8
        data[int(0.45 * sr):int(0.6 * sr)] = 0.8
        intervals = energy_intervals(data, sr, threshold=0.1, min_duration=0.1, min_gap=0.2)
        self.assertEqual(len(intervals), 1)

    def test_silence(self):
        self.assertEqual(energy_intervals(np.zeros(1000, dtype=np.float32), 8000), [])


if __name__ == "__main__":
    unittest.main()

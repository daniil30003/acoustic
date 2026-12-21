# -*- coding: utf-8 -*-
import unittest
import numpy as np
from acustic.audio.peaks import compute_peaks


class TestPeaks(unittest.TestCase):
    def test_shapes(self):
        data = np.sin(np.linspace(0, 50, 1000)).astype(np.float32)
        mins, maxs = compute_peaks(data, 0, 1000, 64)
        self.assertEqual(len(mins), 64)
        self.assertEqual(len(maxs), 64)
        self.assertTrue(np.all(maxs >= mins))

    def test_empty_range(self):
        data = np.ones(100, dtype=np.float32)
        mins, maxs = compute_peaks(data, 50, 50, 8)
        self.assertTrue(np.all(mins == 0))
        self.assertTrue(np.all(maxs == 0))

    def test_more_buckets_than_samples(self):
        data = np.array([0.2, -0.3, 0.4], dtype=np.float32)
        mins, maxs = compute_peaks(data, 0, 3, 10)
        self.assertEqual(len(mins), 10)


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
import unittest

try:
    import numpy as np
    from acustic.audio.peaks import compute_peaks
    HAVE_NUMPY = True
except Exception:
    HAVE_NUMPY = False


@unittest.skipUnless(HAVE_NUMPY, "numpy не установлен")
class TestPeaks(unittest.TestCase):
    def test_envelope_covers_extremes(self):
        data = np.sin(np.linspace(0, 100, 10000)).astype(np.float32)
        mins, maxs = compute_peaks(data, 0, data.size, 200)
        self.assertEqual(mins.size, 200)
        self.assertLessEqual(float(mins.min()), -0.9)
        self.assertGreaterEqual(float(maxs.max()), 0.9)
        self.assertTrue(np.all(maxs >= mins))

    def test_empty_range(self):
        data = np.ones(100, dtype=np.float32)
        mins, maxs = compute_peaks(data, 50, 50, 10)
        self.assertTrue(np.all(mins == 0))
        self.assertTrue(np.all(maxs == 0))

    def test_more_buckets_than_samples(self):
        data = np.array([0.5, -0.5, 0.25], dtype=np.float32)
        mins, maxs = compute_peaks(data, 0, 3, 50)
        self.assertEqual(mins.size, 50)
        self.assertGreaterEqual(float(maxs.max()), 0.5)


if __name__ == "__main__":
    unittest.main()

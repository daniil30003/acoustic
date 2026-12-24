# -*- coding: utf-8 -*-
"""Метрики сравнения движков: первое вступление, T60, корреляция, нормировка."""
import unittest
import numpy as np

from acustic.synth.metrics import (rir_metrics, correlation, decay_t60,
                                   first_arrival, normalize_peak)

FS = 16000


def impulse(delay_s, decay=0.0, n=None, count=1):
    n = n or FS
    x = np.zeros(n, dtype=np.float32)
    for k in range(count):
        i = int((delay_s + k * 0.05) * FS)
        if 0 <= i < n:
            x[i] = np.exp(-decay * (delay_s + k * 0.05))
    return x


class TestMetrics(unittest.TestCase):
    def test_first_arrival_matches_distance(self):
        rir = impulse(1.5 / 343.0)
        m = rir_metrics(rir, FS, distance=1.5)
        self.assertIsNotNone(m["arrival_error_ms"])
        self.assertLess(abs(m["arrival_error_ms"]), 0.2)

    def test_empty_rir(self):
        m = rir_metrics(np.zeros(10), FS, distance=1.0)
        self.assertEqual(m["peak"], 0.0)
        self.assertIsNone(m["first_arrival_ms"])
        self.assertEqual(m["t60_s"], 0.0)

    def test_decay_faster_gives_shorter_t60(self):
        slow = impulse(0.01, decay=6.0, count=60)
        fast = impulse(0.01, decay=30.0, count=60)
        self.assertGreater(decay_t60(slow, FS), decay_t60(fast, FS))

    def test_correlation_self_is_one(self):
        rir = impulse(0.01, decay=8.0, count=40)
        self.assertAlmostEqual(correlation(rir, rir, FS), 1.0, places=5)

    def test_correlation_different_lengths(self):
        a = impulse(0.01, decay=8.0, count=40, n=FS)
        b = impulse(0.01, decay=8.0, count=40, n=FS // 2)
        self.assertGreater(correlation(a, b, FS), 0.8)

    def test_correlation_uncorrelated(self):
        rng = np.random.RandomState(1)
        a = rng.standard_normal(FS).astype(np.float32)
        b = rng.standard_normal(FS).astype(np.float32)
        self.assertLess(abs(correlation(a, b, FS)), 0.3)

    def test_first_arrival_threshold(self):
        x = np.zeros(FS, dtype=np.float32)
        x[100] = 0.001
        x[500] = 1.0
        self.assertAlmostEqual(first_arrival(x, FS), 500 / FS, places=6)

    def test_first_arrival_ignores_bandlimited_pre_ringing(self):
        # Аналог sinc-импульса pyroom: боковые лепестки/пре-ринглинг до пика.
        x = np.zeros(FS, dtype=np.float32)
        center = 500
        x[:] = 0.01 * np.sin(np.arange(FS) * 0.05)  # слабый фон ~1% от пика
        n = np.arange(-400, 401)
        pulse = np.sinc(n * 0.15) * np.hamming(n.size)
        x[center - 400:center + 401] += pulse.astype(np.float32)
        self.assertAlmostEqual(first_arrival(x, FS), center / FS, places=6)

    def test_first_arrival_picks_main_lobe_peak(self):
        x = np.zeros(FS, dtype=np.float32)
        center = 500
        n = np.arange(-400, 401)
        # Основной лепесток sinc: порог 25% пересекается до центра, но пик — в центре.
        x[center - 400:center + 401] = (np.sinc(n * 0.2) * np.hamming(n.size)).astype(np.float32)
        self.assertAlmostEqual(first_arrival(x, FS), center / FS, places=6)


class TestNormalize(unittest.TestCase):
    def test_peak_reaches_target(self):
        a = np.array([0.01, -0.02], dtype=np.float32)
        b = np.array([0.5, -0.9], dtype=np.float32)
        out = normalize_peak([a, b], target=0.89)
        self.assertAlmostEqual(float(np.max(np.abs(out[1]))), 0.89, places=5)

    def test_silence_untouched(self):
        out = normalize_peak([np.zeros(4, dtype=np.float32)])
        self.assertEqual(float(np.max(np.abs(out[0]))), 0.0)

    def test_relative_levels_inside_channel_kept(self):
        a = np.array([0.25, 0.5], dtype=np.float32)
        out = normalize_peak([a])[0]
        self.assertAlmostEqual(float(out[0] / out[1]), 0.5, places=5)


if __name__ == "__main__":
    unittest.main()

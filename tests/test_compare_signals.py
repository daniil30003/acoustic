# -*- coding: utf-8 -*-
"""Тестовые сигналы инструмента сравнения."""
import importlib.util
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent


def load_tool():
    path = ROOT / "tools" / "compare_engines.py"
    spec = importlib.util.spec_from_file_location("cmp_tool", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestDrySignals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tool = load_tool()

    def test_impulse_is_single_sample(self):
        data, rate = self.tool.dry_signal("impulse", 1.0, 16000)
        self.assertEqual(rate, 16000)
        self.assertEqual(int(np.count_nonzero(data)), 1)
        self.assertAlmostEqual(float(np.max(data)), 0.9, places=5)

    def test_click_has_three_bursts(self):
        data, _ = self.tool.dry_signal("click", 3.0, 16000)
        active = np.abs(data) > 0
        breaks = int(np.count_nonzero(np.diff(active.astype(int)) == 1))
        self.assertEqual(breaks, 3)

    def test_sine_and_noise_differ(self):
        sine, _ = self.tool.dry_signal("sine", 1.0, 16000)
        noise, _ = self.tool.dry_signal("noise", 1.0, 16000)
        self.assertFalse(np.allclose(sine, noise))

    def test_length_matches_duration(self):
        for kind in ("impulse", "click", "sine", "noise"):
            data, rate = self.tool.dry_signal(kind, 2.0, 8000)
            self.assertEqual(data.size, 16000, kind)


if __name__ == "__main__":
    unittest.main()

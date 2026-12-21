# -*- coding: utf-8 -*-
"""Дисковый кэш предподсчёта: прямой save/load, cold->warm, разные ключи."""
import os
import tempfile
import unittest
from unittest import mock

import numpy as np

from core.acoustic_simulator import MicrophoneArray
from core.types import Vector3
from ism_custom import build_room, build_table, adaptive_params, Tracer, TracingConfig
from ism_custom.precompute import (_ism_cache_key, _ism_cache_write,
                                   _ism_cache_read, _ism_cache_path)
from precomputation.precomputer import Precomputer


class TestIsmCache(unittest.TestCase):
    def setUp(self):
        self.dims = (5.0, 5.0, 3.0)
        self.a = 0.25
        _, self.thr = adaptive_params(self.dims, self.a)
        self.room = build_room(self.dims, self.a)
        center = np.array([2.5, 2.5, 1.5], np.float32)
        self.arr = MicrophoneArray.tetrahedron(center=center, radius=0.05)

    def test_save_load_direct(self):
        mic = np.asarray(self.arr.positions[0], float)
        raw = Precomputer(self.room, Vector3(*mic), energy_threshold=self.thr).precompute()
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.dict(os.environ, {"ISM_CACHE_DIR": td}):
                key = _ism_cache_key(self.room, mic, self.thr)
                _ism_cache_write(key, raw)
                self.assertTrue(_ism_cache_path(key).is_file())
                d = _ism_cache_read(key)
                self.assertEqual(len(d), len(raw._table))
                n_raw = sum(len(v) for v in raw._table.values())
                n_load = sum(len(v) for v in d.values())
                self.assertEqual(n_raw, n_load)

    def test_cache_roundtrip_and_warm(self):
        mic = np.asarray(self.arr.positions[0], float)
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.dict(os.environ, {"ISM_CACHE_DIR": td}):
                g1, t1, dt1 = build_table(self.room, mic, self.thr, self.a)
                g2, t2, dt2 = build_table(self.room, mic, self.thr, self.a)
                self.assertEqual(t1.num_paths, t2.num_paths)
                self.assertTrue(np.array_equal(t1.dist, t2.dist))
                self.assertTrue(np.array_equal(t1.energy, t2.energy))
                self.assertGreater(dt1, 0.0)
                self.assertEqual(dt2, 0.0)
                rng = np.random.default_rng(0)
                pos = rng.uniform([0.5] * 3, [4.5, 4.5, 2.5], size=(6, 3))
                tr1 = Tracer(g1, t1, mic, TracingConfig())
                tr2 = Tracer(g2, t2, mic, TracingConfig())
                self.assertTrue(np.array_equal(tr1.rirs(pos, 16000, 0.5),
                                               tr2.rirs(pos, 16000, 0.5)))

    def test_different_mic_different_cache(self):
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.dict(os.environ, {"ISM_CACHE_DIR": td}):
                build_table(self.room, np.asarray(self.arr.positions[0], float), self.thr, self.a)
                build_table(self.room, np.asarray(self.arr.positions[1], float), self.thr, self.a)
                self.assertEqual(len([f for f in os.listdir(td) if f.endswith(".npz")]), 2)


if __name__ == "__main__":
    unittest.main()

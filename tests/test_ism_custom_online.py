# -*- coding: utf-8 -*-
"""Корректность ism_custom: дефолт совпадает с эталонным старым трейсером.

Эталон — старый OnlineTracer (tracing/online_tracer.py). Проверяем три фикса:
errstate на стену (numpy>=2), key_order='ab', first_bounce_absorption=False.
"""
import unittest
import numpy as np

from core.acoustic_simulator import MicrophoneArray
from core.types import Vector3
from ism_custom import (build_room, build_table, Tracer, TracingConfig,
                        adaptive_params)
from precomputation.precomputer import Precomputer
from tracing.online_tracer import OnlineTracer


class TestIsmCustomCorrectness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dims = (5.0, 5.0, 3.0)
        cls.a = 0.25
        _, cls.thr = adaptive_params(cls.dims, cls.a)
        cls.room = build_room(cls.dims, cls.a)
        center = np.array([d / 2.0 for d in cls.dims], dtype=np.float32)
        array = MicrophoneArray.tetrahedron(center=center, radius=0.05)
        cls.mic = np.asarray(array.positions[0], dtype=float)
        cls.geom, cls.table, _ = build_table(cls.room, cls.mic, cls.thr, cls.a)
        cls.raw = Precomputer(cls.room, Vector3(*cls.mic),
                              energy_threshold=cls.thr).precompute()
        cls.old = OnlineTracer(cls.room, cls.raw, Vector3(*cls.mic))
        rng = np.random.default_rng(0)
        hi = np.array(cls.dims) - 0.5
        cls.pos = rng.uniform([0.5, 0.5, 0.5], hi, size=(8, 3))

    def test_smoke_default_config(self):
        tr = Tracer(self.geom, self.table, self.mic, TracingConfig())
        r = tr.rirs(self.pos, 16000, 0.5)
        self.assertEqual(r.shape, (8, 8000))
        self.assertTrue(np.isfinite(r).all())
        self.assertGreater(np.count_nonzero(r), 0)

    def test_default_key_order_is_ab(self):
        tr = Tracer(self.geom, self.table, self.mic, TracingConfig())
        self.assertEqual(tr.key_order, "ab")

    def test_default_matches_old_tracer(self):
        tr = Tracer(self.geom, self.table, self.mic, TracingConfig())
        for p in self.pos:
            o = self.old.trace_for_position(Vector3(*p))
            n = tr.trace_for_position(p)
            self.assertEqual(len(o), len(n))
            ot = np.sort([h.time for h in o]); nt = np.sort([h.time for h in n])
            oe = np.sort([h.energy for h in o]); ne = np.sort([h.energy for h in n])
            np.testing.assert_allclose(nt, ot, rtol=0.0, atol=1e-12)
            np.testing.assert_allclose(ne, oe, rtol=1e-12, atol=0.0)

    def test_first_bounce_opt_in_multiplies_once(self):
        base = Tracer(self.geom, self.table, self.mic, TracingConfig())
        extra = Tracer(self.geom, self.table, self.mic,
                       TracingConfig(first_bounce_absorption=True))
        _, _, e0 = base.paths(self.pos)
        _, _, e1 = extra.paths(self.pos)
        self.assertEqual(e0.shape, e1.shape)
        np.testing.assert_allclose(e1, e0 * (1.0 - self.a), rtol=1e-12, atol=0.0)

    def test_determinism_same_seed(self):
        tr = Tracer(self.geom, self.table, self.mic, TracingConfig())
        r1 = tr.rirs(self.pos, 16000, 0.5)
        r2 = tr.rirs(self.pos, 16000, 0.5)
        self.assertTrue(np.array_equal(r1, r2))


if __name__ == "__main__":
    unittest.main()

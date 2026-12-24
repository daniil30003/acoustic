# -*- coding: utf-8 -*-
"""Корректность ism_custom: физика прямого пути, порядок ключей, детерминизм.

Старый эталонный OnlineTracer удалён из репозитория; здесь проверяются
инварианты самого движка (1/r, задержка, детерминизм, опциональный множитель).
"""
import unittest
import numpy as np

from core.acoustic_simulator import MicrophoneArray
from ism_custom import (build_room, build_table, Tracer, TracingConfig,
                        adaptive_params, SPEED_OF_SOUND)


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

    def test_default_spherical_spreading_is_enabled(self):
        self.assertTrue(TracingConfig().spherical_spreading)
        tr = Tracer(self.geom, self.table, self.mic, TracingConfig())
        p = np.array([0.8, 4.2, 2.2], dtype=float)
        d = float(np.linalg.norm(p - self.mic))
        hits = tr.trace_for_position(p)
        self.assertTrue(hits)
        self.assertAlmostEqual(hits[0].distance, d, places=9)
        self.assertAlmostEqual(hits[0].time, d / SPEED_OF_SOUND, places=9)
        # Прямой путь: амплитуда 1/r, энергия 1/r^2.
        self.assertAlmostEqual(hits[0].energy, 1.0 / (d * d), places=9)

    def test_spreading_disabled_legacy_direct_level(self):
        tr = Tracer(self.geom, self.table, self.mic,
                    TracingConfig(spherical_spreading=False))
        hits = tr.trace_for_position(self.pos[0])
        self.assertAlmostEqual(hits[0].energy, 1.0, places=12)

    def test_two_distances_follow_inverse_square_energy(self):
        tr = Tracer(self.geom, self.table, self.mic, TracingConfig())
        p1 = np.array([1.1, 2.5, 1.5])
        p2 = np.array([3.1, 2.5, 1.5])
        e1 = tr.trace_for_position(p1)[0].energy
        e2 = tr.trace_for_position(p2)[0].energy
        d1 = float(np.linalg.norm(p1 - self.mic))
        d2 = float(np.linalg.norm(p2 - self.mic))
        self.assertAlmostEqual(e1 / e2, (d2 / d1) ** 2, places=6)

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

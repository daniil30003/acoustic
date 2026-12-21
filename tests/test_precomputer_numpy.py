# -*- coding: utf-8 -*-
"""Эквивалентность векторизованного предподсчёта скалярному (допуск на float-шум).
Наборы ключей и число путей на ключ должны совпадать; значения — в пределах шума.
Печатает диагностику: count_mm (структура) vs value_mm (значения), max_dd/max_de.
"""
import unittest
import numpy as np

from core.acoustic_simulator import MicrophoneArray
from core.types import Vector3
from ism_custom import build_room, adaptive_params
from precomputation.precomputer import Precomputer
from precomputation.precomputer_numpy import precompute_numpy


def canon(t):
    return {k: tuple(sorted((p.distance, p.energy) for p in v)) for k, v in t.items()}


class TestPrecomputerNumpy(unittest.TestCase):
    def _check(self, dims, a):
        _, thr = adaptive_params(dims, a)
        room = build_room(dims, a)
        center = np.array([dims[0] / 2, dims[1] / 2, dims[2] / 2], np.float32)
        mic = MicrophoneArray.tetrahedron(center=center, radius=0.05).positions[0]
        scalar = Precomputer(room, Vector3(*mic), energy_threshold=thr).precompute()._table
        vec = precompute_numpy(room, Vector3(*mic), energy_threshold=thr)._table
        cs, cv = canon(scalar), canon(vec)
        self.assertEqual(set(cs), set(cv), "key sets differ")
        count_mm = 0; value_mm = 0; max_dd = 0.0; max_de = 0.0
        for k in cs:
            vs, vv = cs[k], cv[k]
            if len(vs) != len(vv):
                count_mm += 1
                continue
            bad = False
            for (ds_, es_), (dv, ev) in zip(vs, vv):
                dd = abs(ds_ - dv); de = abs(es_ - ev)
                if dd > max_dd: max_dd = dd
                if de > max_de: max_de = de
                if dd > 1e-6 or de > 1e-9:
                    bad = True
            if bad:
                value_mm += 1
        print("[vec-pre {}] keys={} count_mm={} value_mm={} max_dd={:.3e} max_de={:.3e}".format(
            dims, len(cs), count_mm, value_mm, max_dd, max_de))
        self.assertEqual(count_mm, 0, "path-count mismatches (structural divergence)")
        self.assertEqual(value_mm, 0, "value mismatches beyond float noise")

    def test_small(self):
        self._check((5, 5, 3), 0.25)

    def test_medium(self):
        self._check((10, 10, 4), 0.20)

    def test_big(self):
        self._check((40, 25, 15), 0.05)


if __name__ == "__main__":
    unittest.main()

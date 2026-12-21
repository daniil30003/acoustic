# -*- coding: utf-8 -*-
"""Fused онлайн == покомнатный цикл (побитово для CPU)."""
import unittest
import numpy as np

from core.acoustic_simulator import RoomConfig, MicrophoneArray, SourceTrajectory
from ism_custom import ISMSimulator


class TestFused(unittest.TestCase):
    def test_fused_equals_loop(self):
        rc = RoomConfig(dimensions=(5.0, 5.0, 3.0), absorption=0.25)
        center = np.array([2.5, 2.5, 1.5], np.float32)
        arr = MicrophoneArray.tetrahedron(center=center, radius=0.05)
        sim = ISMSimulator(rc, arr)
        rng = np.random.default_rng(0)
        pos = rng.uniform([0.5] * 3, [4.5, 4.5, 2.5], size=(10, 3))
        traj = SourceTrajectory(positions=pos, sample_rate=16000, step_duration=0.05)
        fused = sim.simulate(traj, tmax=0.5)
        per = [tr.rirs(pos, 16000, 0.5) for tr in sim.tracers]
        loop = [np.stack([p[k] for p in per], 0) for k in range(len(pos))]
        self.assertEqual(len(fused), len(loop))
        for a, b in zip(fused, loop):
            self.assertTrue(np.array_equal(a, b))


if __name__ == "__main__":
    unittest.main()

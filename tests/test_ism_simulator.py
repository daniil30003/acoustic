# -*- coding: utf-8 -*-
"""ISMSimulator: общая геометрия на микрофоны, форма выхода, детерминизм."""
import unittest
import numpy as np

from core.acoustic_simulator import RoomConfig, MicrophoneArray, SourceTrajectory
from ism_custom import ISMSimulator


class TestISMSimulator(unittest.TestCase):
    def setUp(self):
        self.rc = RoomConfig(dimensions=(5.0, 5.0, 3.0), absorption=0.25)
        center = np.array([2.5, 2.5, 1.5], np.float32)
        self.arr = MicrophoneArray.tetrahedron(center=center, radius=0.05)

    def test_geometry_shared(self):
        sim = ISMSimulator(self.rc, self.arr)
        self.assertEqual(len(sim.tracers), 4)
        for tr in sim.tracers:
            self.assertIs(tr.geom, sim.geom)

    def test_simulate_shape_and_determinism(self):
        sim = ISMSimulator(self.rc, self.arr)
        rng = np.random.default_rng(0)
        pos = rng.uniform([0.5] * 3, [4.5, 4.5, 2.5], size=(6, 3))
        traj = SourceTrajectory(positions=pos, sample_rate=16000, step_duration=0.05)
        r1 = sim.simulate(traj, tmax=0.5)
        r2 = sim.simulate(traj, tmax=0.5)
        self.assertEqual(len(r1), 6)
        self.assertEqual(r1[0].shape, (4, 8000))
        for a, b in zip(r1, r2):
            self.assertTrue(np.array_equal(a, b))


if __name__ == "__main__":
    unittest.main()

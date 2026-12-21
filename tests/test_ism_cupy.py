# -*- coding: utf-8 -*-
"""GPU-онлайн (cupy) той же схемы ~ CPU-онлайн. Skip если cupy нет."""
import unittest
import numpy as np

try:
    import cupy  # noqa: F401
    HAS_CUPY = True
except Exception:
    HAS_CUPY = False

from core.acoustic_simulator import RoomConfig, MicrophoneArray, SourceTrajectory
from ism_custom import ISMSimulator, TracingConfig


@unittest.skipUnless(HAS_CUPY, "cupy not available")
class TestIsmCupy(unittest.TestCase):
    def setUp(self):
        self.rc = RoomConfig(dimensions=(5.0, 5.0, 3.0), absorption=0.25)
        center = np.array([2.5, 2.5, 1.5], np.float32)
        self.arr = MicrophoneArray.tetrahedron(center=center, radius=0.05)
        rng = np.random.default_rng(0)
        self.pos = rng.uniform([0.5] * 3, [4.5, 4.5, 2.5], size=(8, 3))
        self.traj = SourceTrajectory(positions=self.pos, sample_rate=16000, step_duration=0.05)

    def test_cupy_matches_cpu(self):
        cpu = ISMSimulator(self.rc, self.arr, config=TracingConfig(backend="numpy"))
        gpu = ISMSimulator(self.rc, self.arr, config=TracingConfig(backend="cupy"))
        rc = cpu.simulate(self.traj, tmax=0.5)
        rg = gpu.simulate(self.traj, tmax=0.5)
        self.assertEqual(len(rc), len(rg))
        for a, b in zip(rc, rg):
            self.assertEqual(a.shape, b.shape)
            np.testing.assert_allclose(b, a, rtol=1e-4, atol=1e-6)


if __name__ == "__main__":
    unittest.main()

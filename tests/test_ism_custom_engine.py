# -*- coding: utf-8 -*-
"""Движок ism_custom: per-mic предподсчёт, межканальные различия, abs6."""
import unittest
import numpy as np
from acustic.synth import registry
from acustic.synth.render import mic_positions

EXPECTED = {"pyroom", "gpurir", "ism_custom", "ism_custom_gpu"}


class TestRegistryIsm(unittest.TestCase):
    def test_four_ids(self):
        self.assertEqual({e.id for e in registry.engines()}, EXPECTED)

    def test_ism_available(self):
        engine = registry.get("ism_custom")
        self.assertTrue(engine.available(), engine.reason)


class TestIsmSimulator(unittest.TestCase):
    def _make(self, abs6=None):
        from core.acoustic_simulator import RoomConfig, MicrophoneArray, SourceTrajectory
        from ism_custom.simulator import ISMSimulator
        from ism_custom.config import TracingConfig
        center = np.array([2.0, 1.5, 1.3])
        mics = MicrophoneArray(np.asarray(mic_positions(center, 0.05), dtype=float))
        kwargs = {}
        if abs6 is not None:
            kwargs["abs6"] = abs6
        sim = ISMSimulator(RoomConfig((4.0, 3.0, 2.6), 0.5), mics,
                           config=TracingConfig(backend="numpy"),
                           patch_size=1.5, energy_threshold=0.05, **kwargs)
        return sim, SourceTrajectory

    def test_precompute_per_mic(self):
        sim, _ = self._make()
        self.assertEqual(len(sim.tracers), 4)

    def test_rir_shape_and_spatial_difference(self):
        sim, ST = self._make()
        traj = ST(np.array([[1.0, 1.0, 1.0], [2.5, 2.0, 1.6]]), 8000, 0.5)
        rirs = sim.simulate(traj, tmax=0.3)
        self.assertEqual(len(rirs), 2)
        self.assertEqual(rirs[0].shape[0], 4)
        self.assertFalse(np.array_equal(rirs[0][0], rirs[0][1]))

    def test_per_surface_absorption_applied(self):
        sim, _ = self._make(abs6=[0.4, 0.4, 0.4, 0.4, 0.1, 0.8])
        values = {round(float(v), 3) for v in np.asarray(sim.geom.absorption)}
        self.assertIn(0.1, values)
        self.assertIn(0.8, values)
        self.assertGreater(len(values), 1)


class TestAdapterIsm(unittest.TestCase):
    def test_ir_four_channels(self):
        engine = registry.get("ism_custom")
        room = {"dims": [3.0, 2.5, 2.4], "reflect": 0.5}
        mics = mic_positions([1.5, 1.25, 1.2], 0.05)
        irs = engine.ir(room, [[1.0, 1.0, 1.0]], mics, 8000, {})
        self.assertEqual(len(irs), 4)
        self.assertTrue(all(len(x) > 0 for x in irs))


if __name__ == "__main__":
    unittest.main()

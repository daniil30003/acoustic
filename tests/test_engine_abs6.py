# -*- coding: utf-8 -*-
"""Поглощение по поверхностям доходит до движка и разделяет кэш."""
import unittest
from pathlib import Path

from acustic.synth import engines
from acustic.synth.contract import CONTRACT_VERSION

ROOT = Path(__file__).resolve().parent.parent


class RecordingSpec:
    def __init__(self):
        self.calls = []

    def create(self, room_config, mic_array, params):
        self.calls.append(dict(params or {}))
        return object()


def make_engine(recorder):
    spec = {"id": "probe", "title": "probe", "params": [], "version": CONTRACT_VERSION,
            "create": recorder.create, "file": "probe.py"}
    return engines._SimulatorEngine("probe", spec, {})


class TestAbs6Passthrough(unittest.TestCase):
    def setUp(self):
        self.rec = RecordingSpec()
        self.engine = make_engine(self.rec)
        self.mics = [[2.0, 2.0, 1.5], [2.1, 2.0, 1.5],
                     [2.0, 2.1, 1.5], [2.0, 2.0, 1.6]]

    def test_abs6_reaches_create(self):
        room = {"dims": [4.0, 4.0, 3.0], "reflect": 0.5,
                "abs6": [0.4, 0.4, 0.4, 0.4, 0.1, 0.8]}
        self.engine._simulator(room, self.mics, {})
        self.assertEqual(self.rec.calls[-1]["abs6"], [0.4, 0.4, 0.4, 0.4, 0.1, 0.8])

    def test_cache_separated_by_abs6(self):
        a = {"dims": [4.0, 4.0, 3.0], "reflect": 0.5, "abs6": [0.4] * 6}
        b = {"dims": [4.0, 4.0, 3.0], "reflect": 0.5, "abs6": [0.4] * 4 + [0.1, 0.8]}
        first = self.engine._simulator(a, self.mics, {})
        second = self.engine._simulator(b, self.mics, {})
        self.assertIsNot(first, second)
        self.assertEqual(len(self.rec.calls), 2)

    def test_cache_reused_for_same_room(self):
        room = {"dims": [4.0, 4.0, 3.0], "reflect": 0.5, "abs6": [0.4] * 6}
        first = self.engine._simulator(room, self.mics, {})
        second = self.engine._simulator(dict(room), self.mics, {})
        self.assertIs(first, second)

    def test_no_abs6_keeps_scalar(self):
        room = {"dims": [4.0, 4.0, 3.0], "reflect": 0.5}
        self.engine._simulator(room, self.mics, {})
        self.assertNotIn("abs6", self.rec.calls[-1])


class TestAdapterSources(unittest.TestCase):
    def test_ism_adapters_accept_abs6(self):
        for name in ("ism_custom_simulator.py", "ism_custom_gpu_simulator.py"):
            text = (ROOT / "simulators" / name).read_text(encoding="utf-8")
            self.assertIn('kwargs["abs6"]', text, name)

    def test_gpurir_uses_abs6_for_beta(self):
        text = (ROOT / "simulators" / "gpurir_simulator.py").read_text(encoding="utf-8")
        self.assertIn("def _beta", text)
        self.assertIn("beta=self._beta()", text)

    def test_pyroom_uses_wall_materials(self):
        text = (ROOT / "simulators" / "pyroomacoustics_simulator.py").read_text(encoding="utf-8")
        self.assertIn("WALL_KEYS", text)
        self.assertIn("def _materials", text)


if __name__ == "__main__":
    unittest.main()

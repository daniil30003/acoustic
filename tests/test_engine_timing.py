# -*- coding: utf-8 -*-
"""Сверка задержки прямого пути и причинности RIR для доступных движков."""
import unittest
import numpy as np

from acustic.synth import registry
from acustic.synth.metrics import rir_metrics
from acustic.synth.render import mic_positions

try:
    import pyroomacoustics as pra
    HAS_PYROOM = True
except Exception:
    pra = None
    HAS_PYROOM = False


class TestEngineTiming(unittest.TestCase):
    def _case(self):
        dims = (4.0, 3.0, 2.6)
        alpha = 0.2
        center = [d / 2.0 for d in dims]
        mics = mic_positions(center, 0.05)
        source = [center[0] + 1.5, center[1], center[2]]
        dist = float(np.linalg.norm(np.asarray(source) - np.asarray(mics[0])))
        room = {"dims": list(dims), "reflect": 1.0 - alpha,
                "abs6": [alpha] * 6, "t60": 0.4, "motion": "static"}
        return room, source, mics, dist

    def _check_engine(self, engine_id):
        engine = registry.get(engine_id)
        self.assertIsNotNone(engine)
        if not engine.available():
            self.skipTest("{} недоступен: {}".format(engine_id, engine.reason))
        room, source, mics, dist = self._case()
        ir = engine.ir(room, [source], mics, 16000,
                       {"rir_duration": 0.3, "max_order": 6})[0]
        metrics = rir_metrics(ir, 16000, dist)
        self.assertEqual(metrics["length"], int(0.3 * 16000))
        self.assertLess(abs(metrics["arrival_error_ms"]), 0.2,
                        "{}: first={} expected={}".format(
                            engine_id, metrics["first_arrival_ms"],
                            metrics["expected_first_ms"]))
        # До прямого прихода не должно быть энергии (нет сдвига/пре-ринглинга).
        expected_index = int(round(dist / 343.0 * 16000))
        self.assertEqual(float(np.max(np.abs(ir[:max(0, expected_index - 45)]))), 0.0)

    def test_ism_custom_direct_delay(self):
        self._check_engine("ism_custom")

    @unittest.skipUnless(HAS_PYROOM, "pyroomacoustics недоступен")
    def test_pyroom_direct_delay_and_global_constants_restored(self):
        before = (pra.constants.get("rir_hpf_enable"),
                  pra.constants.get("frac_delay_length"))
        self._check_engine("pyroom")
        after = (pra.constants.get("rir_hpf_enable"),
                 pra.constants.get("frac_delay_length"))
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()

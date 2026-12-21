# -*- coding: utf-8 -*-
"""Шов: адаптеры объявляют себя, параметры зависят от движка, четыре движка."""
import unittest
from pathlib import Path

from acustic.synth import registry, engines
from acustic.synth.contract import CONTRACT_VERSION, split_params, defaults

ORDER = ["pyroom", "gpurir", "ism_custom", "ism_custom_gpu"]
EXPECTED = set(ORDER)
ROOT = Path(__file__).resolve().parent.parent


class TestContract(unittest.TestCase):
    def test_all_engines_declared(self):
        found, errors = engines.discovered()
        self.assertTrue(found, errors)
        for ident, spec in found.items():
            self.assertEqual(spec["version"], CONTRACT_VERSION, ident)
            self.assertTrue(callable(spec["create"]), ident)

    def test_registry_has_four(self):
        self.assertEqual({e.id for e in registry.engines()}, EXPECTED)

    def test_order_is_stable(self):
        self.assertEqual(engines.engine_ids()[:4], ORDER)

    def test_params_differ_per_engine(self):
        keys = {e.id: {p["key"] for p in e.params_schema()} for e in registry.engines()}
        self.assertEqual(keys["ism_custom"], {"patch_size", "energy_threshold"})
        self.assertEqual(keys["ism_custom_gpu"], {"patch_size", "energy_threshold"})
        self.assertIn("max_order", keys["pyroom"])
        self.assertIn("tdiff", keys["gpurir"])
        self.assertNotIn("max_order", keys["ism_custom"])

    def test_ism_params_go_to_constructor(self):
        engine = registry.get("ism_custom")
        create, simulate = split_params(engine.params_schema(),
                                        {"patch_size": 0.5, "energy_threshold": 0.01})
        self.assertEqual(set(create), {"patch_size", "energy_threshold"})
        self.assertEqual(simulate, {})

    def test_defaults_cover_schema(self):
        for engine in registry.engines():
            schema = engine.params_schema()
            self.assertEqual(set(defaults(schema)), {p["key"] for p in schema})

    def test_gpu_variant_honest(self):
        try:
            import cupy as cp
            present = cp.cuda.runtime.getDeviceCount() > 0
        except Exception:
            present = False
        engine = registry.get("ism_custom_gpu")
        self.assertEqual(bool(engine.available()), present)
        if not present:
            self.assertTrue(engine.reason.strip())


class TestSynthUi(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / "acustic" / "ui" / "synth.py").read_text(encoding="utf-8")

    def test_dynamic_params(self):
        self.assertIn("params_schema()", self.text)
        self.assertIn("_reload_params", self.text)

    def test_engine_folders(self):
        self.assertIn("renders_dir(self._controller, self._engine_id)", self.text)

    def test_no_manifest_write(self):
        self.assertNotIn("write_manifest", self.text)

    def test_compare_is_n_engines(self):
        self.assertIn("_rendered_engines", self.text)
        self.assertIn("for ident in engines:", self.text)
        self.assertNotIn("engine_a", self.text)

    def test_dead_noise_control_gone(self):
        self.assertNotIn("spin_noise", self.text)


if __name__ == "__main__":
    unittest.main()

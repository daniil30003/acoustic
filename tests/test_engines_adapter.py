# -*- coding: utf-8 -*-
import unittest
import numpy as np
from acustic.synth import registry, engines

EXPECTED = {"pyroom", "gpurir", "ism_custom", "ism_custom_gpu"}


class TestRegistry(unittest.TestCase):
    def test_four_ids(self):
        self.assertEqual({e.id for e in registry.engines()}, EXPECTED)

    def test_get_and_reload(self):
        self.assertIsNone(registry.get("nope"))
        self.assertIsNone(registry.get("custom"))
        self.assertIsNotNone(registry.get("ism_custom"))
        self.assertIsNotNone(registry.get("ism_custom_gpu"))
        self.assertEqual(len(registry.reload()), 4)

    def test_titles_neutral(self):
        for engine in registry.engines():
            self.assertNotIn("твоя", engine.title.lower())


class TestPad(unittest.TestCase):
    def test_pad_equalizes(self):
        out = engines._pad([np.zeros(3, dtype=np.float32), np.ones(5, dtype=np.float32)])
        self.assertEqual({len(x) for x in out}, {5})
        self.assertEqual(out[0].dtype, np.float32)


if __name__ == "__main__":
    unittest.main()

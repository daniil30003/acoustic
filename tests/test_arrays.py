# -*- coding: utf-8 -*-
"""Микрофонные массивы: поворот, размещение, пресеты, проверка."""
import unittest

import numpy as np

from acustic.synth.arrays import (FORWARD, NOMINAL_RADIUS, normalize, place_array,
                                  preset_by_id, presets, rotation_to, validate)
from acustic.synth.render import mic_positions


class TestRotation(unittest.TestCase):
    def test_forward_is_identity(self):
        self.assertTrue(np.allclose(rotation_to(FORWARD), np.eye(3)))

    def test_opposite_is_rotation(self):
        rot = rotation_to([-1.0, 0.0, 0.0])
        self.assertTrue(np.allclose(rot @ np.array([1.0, 0.0, 0.0]), [-1.0, 0.0, 0.0]))
        self.assertAlmostEqual(float(np.linalg.det(rot)), 1.0, places=6)

    def test_maps_forward_to_direction(self):
        for direction in ([0, 1, 0], [0, 0, 1], [1, 1, 1], [-2, 3, 0.5]):
            rot = rotation_to(direction)
            got = rot @ np.array(FORWARD)
            self.assertTrue(np.allclose(got, normalize(direction), atol=1e-9))

    def test_zero_direction_falls_back(self):
        self.assertTrue(np.allclose(normalize([0, 0, 0]), FORWARD))

    def test_orthogonal(self):
        rot = rotation_to([0.3, -0.7, 0.2])
        self.assertTrue(np.allclose(rot @ rot.T, np.eye(3), atol=1e-9))


class TestPlacement(unittest.TestCase):
    def test_tetra_preset_matches_legacy(self):
        spec = preset_by_id("tetra4")
        center = [2.0, 2.0, 1.5]
        got = np.asarray(place_array(spec["positions"], center))
        want = np.asarray(mic_positions(center, NOMINAL_RADIUS))
        self.assertTrue(np.allclose(got, want, atol=1e-9))

    def test_anchor_shifts_all(self):
        spec = preset_by_id("square4")
        a = np.asarray(place_array(spec["positions"], [0, 0, 0]))
        b = np.asarray(place_array(spec["positions"], [1, 2, 3]))
        self.assertTrue(np.allclose(b - a, [1, 2, 3]))

    def test_scale_multiplies_offsets(self):
        spec = preset_by_id("line2")
        one = np.asarray(place_array(spec["positions"], [0, 0, 0], scale=1.0))
        two = np.asarray(place_array(spec["positions"], [0, 0, 0], scale=2.0))
        self.assertTrue(np.allclose(two, one * 2.0))

    def test_direction_rotates_layout(self):
        spec = preset_by_id("line2")
        along_x = np.asarray(place_array(spec["positions"], [0, 0, 0], [1, 0, 0]))
        along_y = np.asarray(place_array(spec["positions"], [0, 0, 0], [0, 1, 0]))
        self.assertFalse(np.allclose(along_x, along_y))
        self.assertAlmostEqual(float(abs(along_y[0][1])), NOMINAL_RADIUS, places=6)


class TestPresets(unittest.TestCase):
    def test_all_presets_valid(self):
        for item in presets():
            self.assertEqual(validate(item["positions"]), "", item["id"])
            self.assertGreaterEqual(len(item["positions"]), 2)

    def test_channel_counts(self):
        counts = {p["id"]: len(p["positions"]) for p in presets()}
        self.assertEqual(counts["tetra4"], 4)
        self.assertEqual(counts["circle6"], 6)
        self.assertEqual(counts["cube8"], 8)

    def test_unknown_id_falls_back(self):
        self.assertEqual(preset_by_id("nope")["id"], "tetra4")


class TestValidate(unittest.TestCase):
    def test_too_few(self):
        self.assertTrue(validate([[0, 0, 0]]))

    def test_coincident(self):
        self.assertTrue(validate([[0, 0, 0], [0, 0, 0]]))

    def test_zero_direction(self):
        self.assertTrue(validate([[0, 0, 0], [0.1, 0, 0]], [0, 0, 0]))

    def test_good(self):
        self.assertEqual(validate([[0, 0, 0], [0.05, 0, 0]]), "")


if __name__ == "__main__":
    unittest.main()

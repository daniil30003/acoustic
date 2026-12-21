# -*- coding: utf-8 -*-
import unittest
from acustic.model.schema import RoomSpec
from acustic.sampling import space


class TestSpace(unittest.TestCase):
    def test_absorption_from_reflect_clamps(self):
        self.assertAlmostEqual(space.absorption_from_reflect(0.5), 0.5)
        self.assertAlmostEqual(space.absorption_from_reflect(0.0), 0.98)
        self.assertAlmostEqual(space.absorption_from_reflect(1.0), 0.02)

    def test_t60_roundtrip(self):
        dims = [6.0, 5.0, 3.0]
        alpha = space.absorption_from_t60(dims, 0.5)
        back = space.t60_from_absorption(dims, alpha)
        self.assertAlmostEqual(back, 0.5, places=2)

    def test_room_cells_count(self):
        room = RoomSpec()
        cells = space.room_cells(room)
        self.assertEqual(len(cells), room.bins * room.bins * len(room.motions))

    def test_room_pool_size_and_determinism(self):
        room = RoomSpec()
        a = space.room_pool(room, seed=7)
        b = space.room_pool(room, seed=7)
        self.assertEqual(a, b)
        self.assertEqual(len(a), room.bins * room.bins * len(room.motions) * room.replicates)

    def test_pool_ranges(self):
        room = RoomSpec()
        for entry in space.room_pool(room, seed=1):
            self.assertTrue(all(v >= 2.2 for v in entry["dims"]))
            self.assertGreaterEqual(entry["reflect"], room.reflect_min - 1e-6)
            self.assertLessEqual(entry["reflect"], room.reflect_max + 1e-6)


if __name__ == "__main__":
    unittest.main()

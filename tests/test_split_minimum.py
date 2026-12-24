# -*- coding: utf-8 -*-
"""Включённая часть не остаётся пустой; сторона не уезжает за пределы комнаты."""

import unittest

from acustic.model.schema import (Project, ClassNode, Representative, Recording,
                                  Marking, Scenario, new_id)
from acustic.sampling.plan import build_plan, split_counts, split_shares


def make_project(n_per_class):
    p = Project(name="t")
    p.classes = [ClassNode("a", "A"), ClassNode("b", "B")]
    for cid in ("a", "b"):
        for i in range(n_per_class):
            rid = "{}{}".format(cid, i)
            p.representatives.append(Representative(rid, rid, cid))
            p.recordings.append(Recording("rec_" + rid, "f.wav", 4.0, 16000))
            p.markings.append(Marking(new_id("mk"), "rec_" + rid, rid, 0.4, 2.4))
    p.scenarios = [Scenario("s_a", ["a"], 1.0), Scenario("s_b", ["b"], 1.0),
                   Scenario("s_ab", ["a", "b"], 2.0)]
    p.sampling.budget = 90
    p.sampling.seed = 7
    p.room.bins = 2
    p.room.replicates = 2
    return p


class TestSplitMinimum(unittest.TestCase):
    def test_counts_small_catalog(self):
        shares = {"train": 0.7, "val": 0.15, "test": 0.15}
        counts = split_counts(4, shares)
        self.assertEqual(sum(counts.values()), 4)
        self.assertGreaterEqual(counts["test"], 1)
        self.assertGreaterEqual(counts["val"], 1)

    def test_counts_three_sounds(self):
        counts = split_counts(3, {"train": 0.7, "val": 0.15, "test": 0.15})
        self.assertEqual(counts, {"train": 1, "val": 1, "test": 1})

    def test_counts_two_sounds_prefers_bigger_share(self):
        counts = split_counts(2, {"train": 0.7, "val": 0.15, "test": 0.15})
        self.assertEqual(sum(counts.values()), 2)
        self.assertEqual(counts["train"], 1)

    def test_zero_share_gets_nothing(self):
        counts = split_counts(6, {"train": 0.8, "val": 0.2, "test": 0.0})
        self.assertEqual(counts["test"], 0)
        self.assertEqual(sum(counts.values()), 6)

    def test_exam_not_empty_with_four_sounds(self):
        result = build_plan(make_project(4))
        self.assertGreater(result["coverage"]["split_scenes"]["test"], 0)
        self.assertEqual(result["coverage"]["split_missing"], [])

    def test_sources_inside_room_and_sector_kept(self):
        p = make_project(4)
        result = build_plan(p)
        width = 360.0 / p.sampling.azimuth_sectors
        cond = result["coverage"]["conditions"]
        for scene in result["scenes"]:
            dims = scene["room"]["dims"]
            allowed = cond["test_sectors"] if scene["split"] == "test" else cond["train_sectors"]
            for source in scene["sources"]:
                for point in source["path"]:
                    for axis in range(3):
                        self.assertGreaterEqual(point[axis], 0.3)
                        self.assertLessEqual(point[axis], dims[axis] - 0.3)
                sector = int(source.get("sector", int(source["doa"]["azimuth"] // width)))
                self.assertIn(sector, allowed)


if __name__ == "__main__":
    unittest.main()

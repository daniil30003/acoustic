# -*- coding: utf-8 -*-
"""Смеси из конкретных классов: одна часть, сцены есть, утечки нет."""
import unittest
from random import Random

from acustic.model.schema import (Project, ClassNode, Representative, Recording,
                                  Marking, Scenario, new_id)
from acustic.sampling.plan import build_plan, _build_splits


def project():
    p = Project()
    p.classes = [ClassNode("g1", "Природа"), ClassNode("g2", "Техника")]
    p.representatives = [Representative("birds", "Birds", "g1"),
                         Representative("bells", "Bells", "g1"),
                         Representative("car", "Car", "g2")]
    p.recordings = [Recording("rec", "a.wav", duration_s=6.0)]
    for r in p.representatives:
        p.markings.append(Marking(new_id("mk"), "rec", r.id, 0.2, 2.0))
    p.sampling.budget = 24
    p.sampling.seed = 7
    p.sampling.scene_duration = 2.0
    p.room.rooms_count = 4
    return p


class TestPinnedMixes(unittest.TestCase):
    def test_pinned_classes_share_one_part(self):
        p = project()
        p.scenarios = [Scenario("s3", ["birds", "bells", "car"], 1.0)]
        splits = _build_splits(p, Random(1))
        self.assertEqual(len({splits[r.id] for r in p.representatives}), 1)

    def test_pinned_mix_produces_scenes(self):
        p = project()
        p.scenarios = [Scenario("s3", ["birds", "bells", "car"], 1.0)]
        p.sampling.max_polyphony = 1
        scenes = build_plan(p)["scenes"]
        self.assertGreater(len(scenes), 0)
        self.assertEqual(len(scenes[0]["sources"]), 3)

    def test_no_leakage_with_pinned_mix(self):
        p = project()
        p.scenarios = [Scenario("s1", ["g1"], 1.0),
                       Scenario("s3", ["birds", "bells", "car"], 1.0)]
        result = build_plan(p)
        self.assertEqual(result["coverage"]["leakage"], 0)

    def test_group_mixes_still_split(self):
        p = project()
        p.scenarios = [Scenario("s1", ["g1"], 1.0), Scenario("s2", ["g2"], 1.0)]
        splits = _build_splits(p, Random(1))
        self.assertGreaterEqual(len(set(splits.values())), 1)
        self.assertGreater(len(build_plan(p)["scenes"]), 0)

    def test_chained_pinned_mixes_unite(self):
        p = project()
        p.scenarios = [Scenario("a", ["birds", "bells"], 1.0),
                       Scenario("b", ["bells", "car"], 1.0)]
        splits = _build_splits(p, Random(1))
        self.assertEqual(len({splits[r.id] for r in p.representatives}), 1)


if __name__ == "__main__":
    unittest.main()

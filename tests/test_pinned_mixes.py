# -*- coding: utf-8 -*-
"""Выборка только по группам: смеси из id классов игнорируются, лимит полифонии работает."""
import unittest
from random import Random

from acustic.model.schema import (Project, ClassNode, Representative, Recording,
                                  Marking, Scenario, new_id)
from acustic.sampling.plan import build_plan, _build_splits


def project():
    p = Project()
    p.classes = [ClassNode("g1", "Природа"), ClassNode("g2", "Техника"),
                 ClassNode("g3", "Люди")]
    p.representatives = [Representative("birds", "Birds", "g1"),
                         Representative("bells", "Bells", "g1"),
                         Representative("car", "Car", "g2"),
                         Representative("voice", "Voice", "g3"),
                         Representative("loose", "Без группы", "")]
    p.recordings = [Recording("rec", "a.wav", duration_s=6.0)]
    for r in p.representatives:
        p.markings.append(Marking(new_id("mk"), "rec", r.id, 0.2, 2.0))
    p.sampling.budget = 24
    p.sampling.seed = 7
    p.sampling.scene_duration = 2.0
    p.room.rooms_count = 4
    return p


class TestGroupOnlySampling(unittest.TestCase):
    def test_splits_only_for_usable_group_classes(self):
        p = project()
        p.scenarios = [Scenario("s1", ["g1"], 1.0)]
        splits = _build_splits(p, Random(1))
        self.assertIn("birds", splits)
        self.assertIn("bells", splits)
        self.assertNotIn("loose", splits)

    def test_representative_id_scenario_is_skipped(self):
        p = project()
        p.scenarios = [Scenario("s3", ["birds", "bells", "car"], 1.0)]
        result = build_plan(p)
        self.assertEqual(result["scenes"], [])
        skipped = result["coverage"]["skipped_scenarios"]
        self.assertEqual(skipped[0]["id"], "s3")

    def test_max_polyphony_blocks_three_groups(self):
        p = project()
        p.scenarios = [Scenario("s3", ["g1", "g2", "g3"], 1.0)]
        p.sampling.max_polyphony = 2
        p.sampling.allow_triples = False
        result = build_plan(p)
        self.assertEqual(result["scenes"], [])
        self.assertTrue(result["coverage"]["skipped_scenarios"])
        p.sampling.max_polyphony = 3
        p.sampling.allow_triples = True
        result = build_plan(p)
        self.assertGreater(len(result["scenes"]), 0)
        self.assertEqual(len(result["scenes"][0]["sources"]), 3)

    def test_no_leakage_between_parts(self):
        p = project()
        p.scenarios = [Scenario("s1", ["g1"], 1.0),
                       Scenario("s12", ["g1", "g2"], 2.0),
                       Scenario("s3", ["g3"], 1.0)]
        result = build_plan(p)
        self.assertGreater(len(result["scenes"]), 0)
        self.assertEqual(result["coverage"]["leakage"], 0)
        parts = {}
        for scene in result["scenes"]:
            for source in scene["sources"]:
                parts.setdefault(source["representative_id"], set()).add(scene["split"])
        self.assertTrue(all(len(value) == 1 for value in parts.values()))


if __name__ == "__main__":
    unittest.main()

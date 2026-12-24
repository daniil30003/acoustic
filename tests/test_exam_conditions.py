# -*- coding: utf-8 -*-
"""Экзамен в новых условиях, деление по звукам, тройные смеси."""

import unittest

from acustic.model.schema import (Project, ClassNode, Representative, Recording,
                                  Marking, Scenario, new_id)
from acustic.sampling.plan import build_plan, split_shares


def make_project(n_per_class=4, budget=120, classes=("a", "b", "c")):
    p = Project(name="test")
    p.classes = [ClassNode(cid, cid.upper()) for cid in classes]
    for cid in classes:
        for i in range(n_per_class):
            rid = "rep_{}_{}".format(cid, i)
            p.representatives.append(Representative(rid, rid, cid))
            rec_id = "rec_" + rid
            p.recordings.append(Recording(rec_id, "f.wav", 4.0, 16000))
            p.markings.append(Marking(new_id("mk"), rec_id, rid, 0.5, 2.5))
    p.scenarios = [Scenario("s_" + cid, [cid], 1.0) for cid in classes]
    for i in range(len(classes)):
        for j in range(i + 1, len(classes)):
            p.scenarios.append(Scenario("s_{}_{}".format(classes[i], classes[j]),
                                        [classes[i], classes[j]], 2.0))
    p.sampling.budget = budget
    p.sampling.seed = 42
    p.sampling.scene_duration = 6.0
    p.room.bins = 2
    p.room.replicates = 3
    return p


class TestExam(unittest.TestCase):
    def test_shares_sum_to_one(self):
        p = make_project()
        p.sampling.split_train = 2.0
        p.sampling.split_val = 1.0
        p.sampling.split_test = 1.0
        shares = split_shares(p)
        self.assertAlmostEqual(sum(shares.values()), 1.0)
        self.assertAlmostEqual(shares["train"], 0.5)

    def test_exam_uses_held_out_rooms(self):
        p = make_project()
        p.sampling.test_new_conditions = True
        result = build_plan(p)
        cond = result["coverage"]["conditions"]
        self.assertTrue(cond["held_out"])
        train_rooms, test_rooms = set(), set()
        train_sectors, test_sectors = set(), set()
        for scene in result["scenes"]:
            sectors = {int(s.get("sector", int(s["doa"]["azimuth"] //
                                                (360.0 / p.sampling.azimuth_sectors))))
                       for s in scene["sources"]}
            if scene["split"] == "test":
                test_rooms.add(scene["room"]["id"])
                test_sectors |= sectors
                self.assertTrue(scene["room"]["held_out"])
            else:
                train_rooms.add(scene["room"]["id"])
                train_sectors |= sectors
        self.assertTrue(test_rooms)
        self.assertTrue(train_rooms)
        self.assertFalse(train_rooms & test_rooms)
        self.assertFalse(train_sectors & test_sectors)

    def test_exam_same_conditions_when_disabled(self):
        p = make_project()
        p.sampling.test_new_conditions = False
        result = build_plan(p)
        self.assertFalse(result["coverage"]["conditions"]["held_out"])
        self.assertTrue(all(not s["room"]["held_out"] for s in result["scenes"]))

    def test_no_sound_in_two_parts(self):
        result = build_plan(make_project())
        parts = {}
        for scene in result["scenes"]:
            for source in scene["sources"]:
                parts.setdefault(source["representative_id"], set()).add(scene["split"])
        self.assertTrue(all(len(value) == 1 for value in parts.values()))
        self.assertEqual(result["coverage"]["leakage"], 0)

    def test_scene_split_matches_sources(self):
        result = build_plan(make_project())
        for scene in result["scenes"]:
            self.assertTrue(all(s["split"] == scene["split"] for s in scene["sources"]))

    def test_budget_respected(self):
        result = build_plan(make_project(budget=120))
        counts = {}
        for scene in result["scenes"]:
            counts[scene["scenario_id"]] = counts.get(scene["scenario_id"], 0) + 1
        for scenario_id, info in result["coverage"]["scenarios"].items():
            self.assertEqual(counts.get(scenario_id, 0), info["requested"])

    def test_triples(self):
        p = make_project()
        p.sampling.allow_triples = True
        p.sampling.max_polyphony = 3
        p.scenarios.append(Scenario("s_abc", ["a", "b", "c"], 3.0))
        result = build_plan(p)
        triple = [s for s in result["scenes"] if s["scenario_id"] == "s_abc"]
        self.assertTrue(triple)
        self.assertTrue(all(len(s["sources"]) == 3 for s in triple))

    def test_deterministic(self):
        p = make_project()
        self.assertEqual(build_plan(p)["scenes"], build_plan(p)["scenes"])


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
import unittest

from acustic.model.schema import (
    Project, ClassNode, Representative, Recording, Marking, Scenario, new_id,
)
from acustic.sampling.space import (room_cells, room_pool, absorption_from_t60,
                                    absorption_from_reflect, t60_from_absorption,
                                    reflect_from_t60)
from acustic.sampling.plan import build_plan, max_instances_for_budget


def make_project(n_per_class=3, budget=60, bins=1, replicates=2):
    p = Project(name="test")
    p.classes = [ClassNode("a", "A"), ClassNode("b", "B")]
    for cid in ("a", "b"):
        for i in range(n_per_class):
            rid = "rep_{}_{}".format(cid, i)
            p.representatives.append(Representative(rid, rid, cid))
            rec_id = "rec_" + rid
            p.recordings.append(Recording(rec_id, "f.wav", 4.0, 16000))
            p.markings.append(Marking(new_id("mk"), rec_id, rid, 0.5, 2.5))
    p.scenarios = [
        Scenario("s_a", ["a"], 1.0),
        Scenario("s_b", ["b"], 1.0),
        Scenario("s_ab", ["a", "b"], 2.0),
    ]
    p.sampling.budget = budget
    p.sampling.seed = 42
    p.sampling.scene_duration = 6.0
    p.room.bins = bins
    p.room.replicates = replicates
    return p


class TestSpace(unittest.TestCase):
    def test_cells(self):
        p = make_project()
        self.assertEqual(len(room_cells(p.room)), p.room.bins ** 2 * len(p.room.motions))

    def test_pool(self):
        p = make_project()
        pool = room_pool(p.room, seed=1)
        self.assertEqual(len(pool), len(room_cells(p.room)) * p.room.replicates)
        for entry in pool:
            self.assertEqual(len(entry["dims"]), 3)
            self.assertEqual(len(entry["abs6"]), 6)
            self.assertGreater(entry["t60"], 0.0)
            self.assertGreaterEqual(entry["reflect"], p.room.reflect_min - 1e-6)
            self.assertLessEqual(entry["reflect"], p.room.reflect_max + 1e-6)

    def test_pool_deterministic(self):
        p = make_project()
        self.assertEqual(room_pool(p.room, seed=7), room_pool(p.room, seed=7))

    def test_absorption_bounds(self):
        value = absorption_from_t60([8, 6, 3], 0.5)
        self.assertGreater(value, 0.02)
        self.assertLess(value, 0.85)

    def test_reflect_roundtrip(self):
        dims = [7.0, 5.0, 3.0]
        alpha = absorption_from_reflect(0.6)
        t60 = t60_from_absorption(dims, alpha)
        self.assertAlmostEqual(reflect_from_t60(t60, dims), 0.6, places=6)

    def test_three_way_split(self):
        p = make_project(n_per_class=4, budget=40)
        p.sampling.split_train = 0.5
        p.sampling.split_val = 0.25
        p.sampling.split_test = 0.25
        result = build_plan(p)
        counts = result["coverage"]["splits"]
        self.assertGreater(counts["test"], 0)
        self.assertGreater(counts["val"], 0)
        self.assertEqual(result["coverage"]["leakage"], 0)


class TestPlan(unittest.TestCase):
    def test_budget_and_masses(self):
        result = build_plan(make_project(budget=80))
        counts = {}
        for scene in result["scenes"]:
            counts[scene["scenario_id"]] = counts.get(scene["scenario_id"], 0) + 1
        self.assertEqual(counts.get("s_a"), 20)
        self.assertEqual(counts.get("s_b"), 20)
        self.assertEqual(counts.get("s_ab"), 40)

    def test_full_pair_coverage(self):
        result = build_plan(make_project(n_per_class=3, budget=60))
        stat = result["coverage"]["pairs"]["s_ab"]
        self.assertEqual(stat["covered"], stat["total"])
        self.assertAlmostEqual(stat["coverage"], 1.0)

    def test_determinism(self):
        p = make_project()
        self.assertEqual(build_plan(p)["scenes"], build_plan(p)["scenes"])

    def test_splits_disjoint(self):
        result = build_plan(make_project())
        per_rep = {}
        for scene in result["scenes"]:
            for source in scene["sources"]:
                per_rep.setdefault(source["representative_id"], set()).add(source["split"])
        for splits in per_rep.values():
            self.assertEqual(len(splits), 1)
        self.assertEqual(result["coverage"]["leakage"], 0)

    def test_sources_reference_recordings(self):
        result = build_plan(make_project(budget=20))
        p = make_project(budget=20)
        for scene in result["scenes"]:
            for source in scene["sources"]:
                rec = p.find_recording(source["recording_id"])
                self.assertIsNotNone(rec)
                self.assertGreater(source["doa"]["distance"], 0.0)

    def test_unmarked_representatives_excluded(self):
        p = make_project(n_per_class=2, budget=20)
        p.markings = [m for m in p.markings if m.representative_id != "rep_a_0"]
        result = build_plan(p)
        used = {s["representative_id"] for sc in result["scenes"] for s in sc["sources"]}
        self.assertNotIn("rep_a_0", used)

    def test_max_instances_formula(self):
        self.assertEqual(max_instances_for_budget(2000, 5), 12)
        self.assertEqual(max_instances_for_budget(5000, 5), 20)


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
import unittest
from acustic.model.schema import (Project, ClassNode, Representative, Recording,
                                  Marking, Scenario, new_id)
from acustic.sampling.plan import split_counts, split_shares, build_plan, SPLITS


def make_project():
    p = Project(name="t")
    p.classes = [ClassNode("c1", "C1"), ClassNode("c2", "C2")]
    p.representatives = [Representative("r1", "R1", "c1"),
                         Representative("r2", "R2", "c1"),
                         Representative("r3", "R3", "c2"),
                         Representative("r4", "R4", "c2")]
    p.recordings = [Recording("rec1", "a.wav", duration_s=5.0)]
    for r in p.representatives:
        p.markings.append(Marking(new_id("mk"), "rec1", r.id, 0.2, 1.5))
    p.scenarios = [Scenario("s1", ["c1"], 1.0),
                   Scenario("s2", ["c2"], 1.0),
                   Scenario("s12", ["c1", "c2"], 2.0)]
    p.sampling.budget = 24
    p.sampling.seed = 42
    return p


class TestSplitCounts(unittest.TestCase):
    def test_sum_and_minimum(self):
        shares = {"train": 0.7, "val": 0.15, "test": 0.15}
        for n in range(0, 40):
            counts = split_counts(n, shares)
            self.assertEqual(sum(counts.values()), n)
            active = [k for k in SPLITS if shares[k] > 0]
            if n >= len(active):
                self.assertTrue(all(counts[k] >= 1 for k in active))

    def test_small_n_top_share(self):
        counts = split_counts(1, {"train": 0.7, "val": 0.15, "test": 0.15})
        self.assertEqual(counts["train"], 1)
        self.assertEqual(counts["val"], 0)

    def test_shares_normalize(self):
        p = make_project()
        p.sampling.split_train, p.sampling.split_val, p.sampling.split_test = 2, 1, 1
        s = split_shares(p)
        self.assertAlmostEqual(sum(s.values()), 1.0)
        self.assertAlmostEqual(s["train"], 0.5)


class TestBuildPlan(unittest.TestCase):
    def test_scenes_and_no_leakage(self):
        p = make_project()
        result = build_plan(p)
        self.assertGreater(len(result["scenes"]), 0)
        self.assertEqual(result["coverage"]["leakage"], 0)

    def test_deterministic(self):
        p = make_project()
        a = build_plan(p)["scenes"]
        b = build_plan(p)["scenes"]
        self.assertEqual(a, b)

    def test_split_consistent_per_rep(self):
        p = make_project()
        scenes = build_plan(p)["scenes"]
        seen = {}
        for sc in scenes:
            for src in sc["sources"]:
                rid = src["representative_id"]
                seen.setdefault(rid, set()).add(src["split"])
        self.assertTrue(all(len(v) == 1 for v in seen.values()))


if __name__ == "__main__":
    unittest.main()

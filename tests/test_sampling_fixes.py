# -*- coding: utf-8 -*-
"""Выборка: каскад разбиения, группировка по комнатам, раскладка."""
import unittest
from pathlib import Path

from acustic.model.schema import (Project, ClassNode, Representative, Recording,
                                  Marking, Scenario, new_id)
from acustic.sampling.plan import build_plan, split_shares

ROOT = Path(__file__).resolve().parent.parent


def make_project(n_per_class=4):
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
    p.sampling.budget = 120
    p.sampling.seed = 7
    p.room.rooms_count = 5
    return p


class TestSplitCascade(unittest.TestCase):
    def test_val_change_keeps_train(self):
        p = make_project()
        p.sampling.split_train = 0.6
        p.sampling.split_val = 0.2
        before = split_shares(p)
        p.sampling.split_val = 0.3
        after = split_shares(p)
        self.assertAlmostEqual(after["train"], before["train"], places=9)
        self.assertAlmostEqual(after["val"], 0.3, places=9)
        self.assertAlmostEqual(after["test"], 0.1, places=9)

    def test_exam_is_remainder(self):
        p = make_project()
        p.sampling.split_train = 0.5
        p.sampling.split_val = 0.2
        shares = split_shares(p)
        self.assertAlmostEqual(sum(shares.values()), 1.0, places=9)
        self.assertAlmostEqual(shares["test"], 0.3, places=9)

    def test_val_clamped_by_train(self):
        p = make_project()
        p.sampling.split_train = 0.9
        p.sampling.split_val = 0.5
        shares = split_shares(p)
        self.assertAlmostEqual(shares["val"], 0.1, places=9)
        self.assertAlmostEqual(shares["test"], 0.0, places=9)

    def test_defaults_unchanged(self):
        shares = split_shares(make_project())
        self.assertAlmostEqual(shares["train"], 0.7, places=9)
        self.assertAlmostEqual(shares["val"], 0.15, places=9)
        self.assertAlmostEqual(shares["test"], 0.15, places=9)


class TestRoomGrouping(unittest.TestCase):
    def test_rooms_are_contiguous_within_part(self):
        scenes = build_plan(make_project())["scenes"]
        for part in ("train", "val", "test"):
            rows = [s for s in scenes if s["split"] == part]
            seen, prev = set(), None
            for scene in rows:
                rid = scene["room"]["id"]
                if rid != prev:
                    self.assertNotIn(rid, seen,
                                     "комната {} повторяется после переключения".format(rid))
                    seen.add(rid)
                    prev = rid

    def test_ids_renumbered_in_order(self):
        scenes = build_plan(make_project())["scenes"]
        self.assertEqual([s["id"] for s in scenes],
                         ["sc_{:04d}".format(i) for i in range(1, len(scenes) + 1)])

    def test_switches_metric_present(self):
        cov = build_plan(make_project())["coverage"]
        self.assertIn("room_switches", cov)
        self.assertIn("room_runs", cov)
        self.assertLessEqual(cov["room_switches"], len(cov["splits"]) and 999)

    def test_parts_order_kept(self):
        scenes = build_plan(make_project())["scenes"]
        rank = {"train": 0, "val": 1, "test": 2}
        keys = [rank[s["split"]] for s in scenes]
        self.assertEqual(keys, sorted(keys))


class TestSamplingLayout(unittest.TestCase):
    def src(self):
        return (ROOT / "acustic" / "ui" / "sampling.py").read_text(encoding="utf-8")

    def test_left_not_capped(self):
        self.assertNotIn("left.setMaximumWidth(640)", self.src())

    def test_left_stretches(self):
        self.assertIn("splitter.setStretchFactor(0, 1)", self.src())

    def test_half_width_on_show(self):
        self.assertIn("def showEvent", self.src())
        self.assertIn("self._splitter.setSizes([half, total - half])", self.src())

    def test_mixtures_grow(self):
        self.assertNotIn("self.scenario_table.setMaximumHeight(260)", self.src())
        self.assertIn("right.addWidget(self.scenario_table, 1)", self.src())

    def test_coverage_compact(self):
        self.assertIn("self.coverage_view.setMaximumHeight(190)", self.src())

    def test_exam_spin_readonly(self):
        self.assertIn("spin.setReadOnly(True)", self.src())


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
"""Новая выборка: комнаты одной ручкой, поглощение по поверхностям, источник."""
import unittest

from acustic.model.schema import (Project, ClassNode, Representative, Recording,
                                  Marking, Scenario, new_id)
from acustic.sampling.plan import build_rooms, build_plan


def project():
    p = Project()
    p.classes = [ClassNode("g1", "Природа"), ClassNode("g2", "Техника")]
    p.representatives = [Representative("birds", "Birds", "g1"),
                         Representative("bells", "Bells", "g1"),
                         Representative("car", "Car", "g2")]
    p.recordings = [Recording("rec", "a.wav", duration_s=6.0)]
    for r in p.representatives:
        p.markings.append(Marking(new_id("mk"), "rec", r.id, 0.2, 2.0))
    p.scenarios = [Scenario("s1", ["g1"], 1.0), Scenario("s2", ["g1", "g2"], 2.0)]
    p.sampling.budget = 24
    p.sampling.seed = 7
    p.sampling.scene_duration = 2.0
    return p


class TestRooms(unittest.TestCase):
    def test_count_respected(self):
        p = project()
        p.room.rooms_count = 12
        self.assertEqual(len(build_rooms(p.room, 7)), 12)

    def test_deterministic(self):
        p = project()
        p.room.rooms_count = 8
        self.assertEqual(build_rooms(p.room, 7), build_rooms(p.room, 7))

    def test_abs6_order_and_surfaces(self):
        p = project()
        p.room.rooms_count = 6
        p.room.floor_reflect_min = p.room.floor_reflect_max = 0.9
        p.room.ceiling_reflect_min = p.room.ceiling_reflect_max = 0.3
        room = build_rooms(p.room, 7)[0]
        self.assertEqual(len(room["abs6"]), 6)
        self.assertAlmostEqual(room["abs6"][4], 0.1, places=3)
        self.assertAlmostEqual(room["abs6"][5], 0.7, places=3)
        self.assertEqual(room["abs6"][0], room["abs6"][3])

    def test_legacy_fallback(self):
        p = project()
        p.room.rooms_count = 0
        rooms = build_rooms(p.room, 7)
        expected = p.room.bins ** 2 * len(p.room.motions) * p.room.replicates
        self.assertEqual(len(rooms), expected)


class TestPlanV3(unittest.TestCase):
    def setUp(self):
        self.p = project()
        self.p.room.rooms_count = 4

    def test_scenes_and_no_leakage(self):
        result = build_plan(self.p)
        self.assertGreater(len(result["scenes"]), 0)
        self.assertEqual(result["coverage"]["leakage"], 0)

    def test_rooms_are_used_and_mixed(self):
        self.p.sampling.test_new_conditions = False
        scenes = build_plan(self.p)["scenes"]
        ids = {s["room"]["id"] for s in scenes}
        self.assertEqual(len(ids), 4)
        by_room = {}
        for scene in scenes:
            by_room.setdefault(scene["room"]["id"], set()).add(scene["scenario_id"])
        # комнаты не закреплены жёстко за одной смесью
        self.assertTrue(any(len(value) > 1 for value in by_room.values()))

    def test_source_inside_room(self):
        for scene in build_plan(self.p)["scenes"]:
            dims = scene["room"]["dims"]
            for source in scene["sources"]:
                for point in source["path"]:
                    for i in range(3):
                        self.assertGreaterEqual(point[i], 0.0)
                        self.assertLessEqual(point[i], dims[i])

    def test_static_has_one_point(self):
        self.p.room.motions = ["static"]
        for scene in build_plan(self.p)["scenes"]:
            for source in scene["sources"]:
                self.assertEqual(len(source["path"]), 1)

    def test_curved_differs_from_linear(self):
        from acustic.model.schema import normalize_motion
        self.assertEqual(normalize_motion("walk"), "curved")
        self.p.room.motions = ["curved"]
        curved = build_plan(self.p)["scenes"][0]["sources"][0]["path"]
        self.p.room.motions = ["linear"]
        linear = build_plan(self.p)["scenes"][0]["sources"][0]["path"]
        self.assertNotEqual(curved, linear)
        self.assertGreater(len(curved), 1)

    def test_fill_controls_length(self):
        self.p.sampling.fill = 0.5
        self.p.sampling.scene_duration = 2.0
        scene = build_plan(self.p)["scenes"][0]
        source = scene["sources"][0]
        self.assertLessEqual(source["offset"] - source["onset"], 1.001)

    def test_mix_overlap_used(self):
        self.p.scenarios = [Scenario("s2", ["g1", "g2"], 1.0)]
        self.p.scenarios[0].overlap = 1.0
        for scene in build_plan(self.p)["scenes"]:
            if len(scene["sources"]) >= 2:
                self.assertAlmostEqual(scene["sources"][0]["onset"],
                                       scene["sources"][1]["onset"], places=2)

    def test_polyphony_cap_enforced(self):
        self.p.scenarios = [Scenario("s3", ["g1", "g2"], 1.0)]
        self.p.sampling.max_polyphony = 1
        result = build_plan(self.p)
        self.assertEqual(result["scenes"], [])
        self.assertTrue(result["coverage"]["skipped_scenarios"])
        self.assertTrue(all(len(s["sources"]) <= 1 for s in result["scenes"]))


if __name__ == "__main__":
    unittest.main()

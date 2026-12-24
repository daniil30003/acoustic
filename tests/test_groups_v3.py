# -*- coding: utf-8 -*-
"""Плоские группы, выборка только по группам, миграция старой вложенности."""
import unittest
from acustic.model.schema import (Project, ClassNode, Representative, Recording,
                                  Marking, Scenario, new_id)
from acustic.sampling.plan import usable_representatives, build_plan


def old_nested_dict():
    """Старый формат с parent: при загрузке вложенность сворачивается в корень."""
    p = Project()
    p.classes = [ClassNode("root", "Природа"), ClassNode("sub", "Птицы")]
    p.representatives = [Representative("birds", "Birds", "sub"),
                         Representative("bells", "Bells", "root")]
    p.scenarios = [Scenario("s1", ["root"], 1.0)]
    data = p.to_dict()
    data["classes"][1]["parent"] = "root"
    return data


def project():
    p = Project()
    p.classes = [ClassNode("g", "Природа"), ClassNode("other", "Техника")]
    p.representatives = [Representative("birds", "Birds", "g"),
                         Representative("bells", "Bells", "g"),
                         Representative("car", "Car", "other"),
                         Representative("loose", "Без группы", "")]
    p.recordings = [Recording("rec", "a.wav", duration_s=5.0)]
    for r in p.representatives:
        p.markings.append(Marking(new_id("mk"), "rec", r.id, 0.2, 1.5))
    return p


class TestFlatGroups(unittest.TestCase):
    def test_old_nesting_flattened(self):
        q = Project.from_dict(old_nested_dict())
        self.assertFalse(hasattr(q.classes[0], "parent"))
        self.assertEqual({r.class_id for r in q.representatives}, {"root"})

    def test_group_slot(self):
        p = project()
        self.assertEqual({r.id for r in p.representatives_of("g")}, {"birds", "bells"})
        self.assertEqual({r.id for r in usable_representatives(p, "g")}, {"birds", "bells"})

    def test_no_sampling_by_representative_or_ungrouped(self):
        p = project()
        self.assertEqual(usable_representatives(p, "birds"), [])
        self.assertEqual(usable_representatives(p, ""), [])
        p.scenarios = [Scenario("s1", ["g"], 1.0),
                       Scenario("s2", ["birds", "bells"], 1.0),
                       Scenario("s3", ["g"], 1.0)]
        p.sampling.budget = 20
        p.room.rooms_count = 4
        result = build_plan(p)
        self.assertGreater(len(result["scenes"]), 0)
        self.assertEqual(result["coverage"]["leakage"], 0)
        for scene in result["scenes"]:
            self.assertTrue(all(s["class_id"] in ("g", "other") for s in scene["sources"]))
            self.assertNotIn("loose", [s["representative_id"] for s in scene["sources"]])
        skipped_ids = {item["id"] for item in result["coverage"]["skipped_scenarios"]}
        self.assertIn("s2", skipped_ids)


if __name__ == "__main__":
    unittest.main()

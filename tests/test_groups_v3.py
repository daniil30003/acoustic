# -*- coding: utf-8 -*-
"""Плоские группы и сценарии по классам/группам."""
import unittest
from acustic.model.schema import Project, ClassNode, Representative, Recording, Marking, Scenario, new_id
from acustic.sampling.plan import usable_representatives, build_plan


def nested_dict():
    p = Project()
    p.classes = [ClassNode("root", "Природа"), ClassNode("sub", "Птицы", "root")]
    p.representatives = [Representative("birds", "Birds", "sub"),
                         Representative("bells", "Bells", "root")]
    p.scenarios = [Scenario("s1", ["sub", "root"], 1.0)]
    return p.to_dict()


class TestFlatGroups(unittest.TestCase):
    def test_nesting_flattened(self):
        q = Project.from_dict(nested_dict())
        self.assertTrue(all(c.parent == "" for c in q.classes))

    def test_labels_moved_to_root(self):
        q = Project.from_dict(nested_dict())
        self.assertEqual({r.class_id for r in q.representatives}, {"root"})

    def test_scenario_deduplicated(self):
        q = Project.from_dict(nested_dict())
        self.assertEqual(q.scenarios[0].classes, ["root"])


class TestSlots(unittest.TestCase):
    def _project(self):
        p = Project()
        p.classes = [ClassNode("g", "Природа")]
        p.representatives = [Representative("birds", "Birds", "g"),
                             Representative("bells", "Bells", "g")]
        p.recordings = [Recording("rec", "a.wav", duration_s=5.0)]
        for r in p.representatives:
            p.markings.append(Marking(new_id("mk"), "rec", r.id, 0.2, 1.5))
        return p

    def test_group_slot(self):
        p = self._project()
        self.assertEqual({r.id for r in p.representatives_of("g")}, {"birds", "bells"})

    def test_class_slot(self):
        p = self._project()
        self.assertEqual([r.id for r in p.representatives_of("birds")], ["birds"])
        self.assertEqual([r.id for r in usable_representatives(p, "birds")], ["birds"])

    def test_plan_mixed_slots(self):
        p = self._project()
        p.scenarios = [Scenario("s1", ["g"], 1.0), Scenario("s2", ["birds", "bells"], 1.0)]
        p.sampling.budget = 20
        result = build_plan(p)
        self.assertGreater(len(result["scenes"]), 0)
        self.assertEqual(result["coverage"]["leakage"], 0)


if __name__ == "__main__":
    unittest.main()

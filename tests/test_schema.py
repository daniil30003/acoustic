# -*- coding: utf-8 -*-
import unittest

from acustic.model.schema import (
    Project, ClassNode, Representative, Recording, Marking, demo_project, new_id,
)


class TestSchema(unittest.TestCase):
    def test_roundtrip(self):
        p = demo_project()
        q = Project.from_dict(p.to_dict())
        self.assertEqual(len(q.classes), len(p.classes))
        self.assertEqual(len(q.representatives), len(p.representatives))
        self.assertEqual(len(q.recordings), len(p.recordings))
        self.assertEqual(len(q.markings), len(p.markings))
        self.assertEqual(q.room.bins, p.room.bins)
        self.assertEqual(q.sampling.budget, p.sampling.budget)
        self.assertEqual(q.synth.engine, p.synth.engine)

    def test_unknown_fields_ignored(self):
        data = demo_project().to_dict()
        data["room"]["unknown_key"] = 123
        data["synth"]["future_option"] = "x"
        data["representatives"][0]["extra_field"] = 1
        q = Project.from_dict(data)
        self.assertEqual(q.room.bins, 2)
        self.assertEqual(q.synth.engine, type(q.synth)().engine)

    def test_leaf_classes_and_descendants(self):
        p = Project()
        p.classes = [ClassNode("a", "A"), ClassNode("a1", "A1", "a"), ClassNode("b", "B")]
        self.assertEqual({c.id for c in p.leaf_classes()}, {"a1", "b"})
        self.assertIn("a1", p.descendants("a"))
        self.assertNotIn("b", p.descendants("a"))

    def test_representatives_of(self):
        p = Project()
        p.classes = [ClassNode("a", "A"), ClassNode("a1", "A1", "a")]
        p.representatives = [Representative("r1", "R1", "a1"), Representative("r2", "R2", "b")]
        self.assertEqual([r.id for r in p.representatives_of("a")], ["r1"])

    def test_markings_sorted_and_length(self):
        p = Project()
        p.recordings = [Recording("rec", "f.wav", 5.0)]
        p.markings = [
            Marking(new_id("mk"), "rec", "r", 2.0, 3.0),
            Marking(new_id("mk"), "rec", "r", 0.5, 1.0),
        ]
        items = p.markings_of("rec")
        self.assertEqual(items[0].onset, 0.5)
        self.assertAlmostEqual(items[0].length, 0.5)

    def test_class_path(self):
        p = demo_project()
        self.assertEqual(p.class_path("weapon"), "Оружие")

    def test_stats(self):
        s = demo_project().stats()
        self.assertEqual(s["representatives"], 6)
        self.assertEqual(s["classes"], 3)
        self.assertEqual(s["markings"], 0)


if __name__ == "__main__":
    unittest.main()

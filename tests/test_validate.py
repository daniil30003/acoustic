# -*- coding: utf-8 -*-
import unittest

from acustic.io.csvio import Table
from acustic.io import validate
from acustic.model.schema import demo_project


def table(header, rows):
    return Table(header, rows)


class TestValidate(unittest.TestCase):
    def test_missing_columns(self):
        t = table(["recording_id", "onset"], [{"recording_id": "r1", "onset": "1"}])
        r = validate.validate_markings(t, demo_project())
        self.assertFalse(r.ok)

    def test_bad_interval(self):
        p = demo_project()
        t = table(["recording_id", "representative_id", "onset", "offset"],
                  [{"recording_id": "r1", "representative_id": "ak102",
                    "onset": "2.0", "offset": "1.0"}])
        r = validate.validate_markings(t, p)
        self.assertFalse(r.ok)

    def test_unknown_recording(self):
        p = demo_project()
        t = table(["recording_id", "representative_id", "onset", "offset"],
                  [{"recording_id": "нет", "representative_id": "ak102",
                    "onset": "0", "offset": "1"}])
        r = validate.validate_markings(t, p)
        self.assertFalse(r.ok)

    def test_unknown_representative_by_name_resolved(self):
        p = demo_project()
        t = table(["recording_id", "representative_id", "onset", "offset"],
                  [{"recording_id": "r1", "representative_id": "АК-102",
                    "onset": "0", "offset": "1"}])
        r = validate.validate_markings(t, p)
        self.assertTrue(r.warnings)

    def test_representatives_duplicate(self):
        t = table(["representative_id", "name", "class_id"],
                  [{"representative_id": "r", "name": "R", "class_id": "weapon"},
                   {"representative_id": "r", "name": "R2", "class_id": "weapon"}])
        r = validate.validate_representatives(t)
        self.assertFalse(r.ok)

    def test_taxonomy_parent_ignored(self):
        t = table(["class_id", "name", "parent_id"],
                  [{"class_id": "a", "name": "A", "parent_id": "a"}])
        r = validate.validate_taxonomy(t)
        self.assertTrue(r.ok)
        self.assertTrue(r.warnings)
        self.assertIn("parent_id", r.warnings[0])


if __name__ == "__main__":
    unittest.main()

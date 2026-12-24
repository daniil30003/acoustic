# -*- coding: utf-8 -*-
"""Покадровый экспорт без time_step и без per-scene manifest."""
import csv
import json
import tempfile
import unittest
from pathlib import Path

from acustic.synth import render


def scene(duration=1.0):
    return {
        "id": "sc_test", "duration": duration, "seed": 1, "snr": 20.0, "split": "train",
        "classes": ["g"],
        "room": {"dims": [4.0, 4.0, 3.0], "reflect": 0.5, "abs6": [0.5] * 6,
                 "t60": 0.3, "motion": "static", "held_out": False},
        "sources": [
            {"representative_id": "a", "onset": 0.0, "offset": 0.5,
             "path": [[1.0, 2.0, 1.5]], "position": [1.0, 2.0, 1.5]},
            {"representative_id": "b", "onset": 0.5, "offset": 1.0,
             "path": [[3.0, 2.0, 1.5]], "position": [3.0, 2.0, 1.5]},
        ],
    }


NAMES = {"a": "Birds", "b": "Birds"}


class TestEvents(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "e.csv"

    def tearDown(self):
        self._tmp.cleanup()

    def rows(self):
        with self.path.open(encoding="utf-8") as fh:
            return list(csv.DictReader(fh))

    def test_no_time_step_column(self):
        render.write_events_csv(self.path, scene(), 0.05, 16000, NAMES)
        rows = self.rows()
        self.assertEqual(list(rows[0].keys()), render.EVENT_COLUMNS)
        self.assertNotIn("time_step", rows[0])
        self.assertIn("snr_db", rows[0])

    def test_representative_indices(self):
        render.write_events_csv(self.path, scene(), 0.05, 16000, NAMES)
        rows = self.rows()
        self.assertEqual({r["representative"] for r in rows}, {"0", "1"})
        self.assertEqual({r["class"] for r in rows}, {"Birds"})

    def test_row_count(self):
        render.write_events_csv(self.path, scene(1.0), 0.05, 16000, NAMES)
        # только звучащие источники: 10 кадров источника 0 + 10 кадров источника 1
        self.assertEqual(len(self.rows()), 20)

    def test_no_active_column_only_sounding_rows(self):
        render.write_events_csv(self.path, scene(), 0.05, 16000, NAMES)
        rows = self.rows()
        self.assertNotIn("active", rows[0])
        self.assertEqual({r["representative"] for r in rows}, {"0", "1"})
        first = [r for r in rows if r["representative"] == "0"]
        second = [r for r in rows if r["representative"] == "1"]
        self.assertTrue(all(float(r["t"]) < 0.5 for r in first))
        self.assertTrue(all(float(r["t"]) >= 0.5 for r in second))
        self.assertEqual(rows[0]["t"], "0.000")
        self.assertEqual(first[1]["t"], "0.050")

    def test_static_constant_doa(self):
        render.write_events_csv(self.path, scene(), 0.05, 16000, NAMES)
        first = [r for r in self.rows() if r["representative"] == "0"]
        self.assertEqual(len({r["azimuth"] for r in first}), 1)

    def test_scene_row_columns(self):
        row = render.scene_row(scene(), "ism_custom", Path(self._tmp.name) / "x.wav", 0.05)
        self.assertEqual(set(row.keys()), set(render.SCENE_COLUMNS))
        self.assertEqual(row["engine"], "ism_custom")
        self.assertEqual(row["sources"], 2)
        self.assertTrue(row["file"].startswith("renders/ism_custom/"))

    def test_no_manifest_function(self):
        self.assertFalse(hasattr(render, "write_manifest"))


if __name__ == "__main__":
    unittest.main()

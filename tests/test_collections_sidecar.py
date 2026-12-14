# -*- coding: utf-8 -*-
"""Наборы, чтение датасетного CSV, сопоставление меток, откат к оригиналу."""

import shutil
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from acustic.io import sidecar, originals
from acustic.model.project import ProjectController

DATASET_CSV = (
    "class,start,end\n"
    "Birds,0.000,17.600\n"
    "Lawn mower brush cutter and olive shaker,21.170,34.830\n"
    "Bells,34.750,50.650\n"
    "Birds,49.360,59.300\n"
    "Lawn mower brush cutter and olive shaker,53.230,58.050\n"
)


def make_wav(path, seconds=60.0, rate=8000):
    frames = int(seconds * rate)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes((np.sin(np.linspace(0, 900, frames)) * 5000).astype("<i2").tobytes())


class TestParse(unittest.TestCase):
    def test_dataset_format(self):
        rows = sidecar.parse_rows(DATASET_CSV)
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[0]["label"], "Birds")
        self.assertAlmostEqual(rows[0]["offset"], 17.6)
        self.assertEqual(rows[1]["label"], "Lawn mower brush cutter and olive shaker")

    def test_our_format(self):
        text = "representative,class,onset,offset\nПтицы,Птицы,1.0,2.0\n"
        rows = sidecar.parse_rows(text)
        self.assertEqual(rows[0]["label"], "Птицы")
        self.assertEqual(rows[0]["class_name"], "Птицы")

    def test_semicolon_and_decimal_comma(self):
        text = "class;start;end\nBirds;1,5;2,5\n"
        rows = sidecar.parse_rows(text)
        self.assertAlmostEqual(rows[0]["onset"], 1.5)
        self.assertAlmostEqual(rows[0]["offset"], 2.5)

    def test_garbage(self):
        self.assertEqual(sidecar.parse_rows(""), [])
        self.assertEqual(sidecar.parse_rows("a,b\n1,2\n"), [])


class TestCollections(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.dataset = self.root / "dataset" / "esc"
        make_wav(self.dataset / "S-0001.wav")
        (self.dataset / "S-0001.csv").write_text(DATASET_CSV, encoding="utf-8")
        self.controller = ProjectController()
        self.controller.create(self.root / "proj", demo=False)

    def tearDown(self):
        self._tmp.cleanup()

    def test_default_collection_exists(self):
        self.assertEqual(len(self.controller.project.collections), 1)

    def test_reference_import_creates_collection(self):
        rec = self.controller.add_recording_from_file(self.dataset / "S-0001.wav", copy=False)
        collection = self.controller.project.find_collection(rec.collection_id)
        self.assertEqual(collection.name, "esc")
        self.assertEqual(rec.file, "S-0001.wav")
        self.assertTrue(self.controller.resolve_recording_path(rec).is_file())

    def test_relink_after_move(self):
        rec = self.controller.add_recording_from_file(self.dataset / "S-0001.wav", copy=False)
        moved = self.root / "moved"
        shutil.move(str(self.dataset), str(moved))
        result = self.controller.relink_collection(rec.collection_id, moved)
        self.assertEqual(result["missing"], 0)
        self.assertTrue(self.controller.resolve_recording_path(rec).is_file())

    def test_import_marks_unknown_labels_pending(self):
        rec = self.controller.add_recording_from_file(self.dataset / "S-0001.wav", copy=False)
        added = sidecar.import_sidecar(self.controller, rec)
        self.assertEqual(added, 5)
        self.assertEqual(len(self.controller.project.unresolved_markings()), 5)
        labels = {item["label"] for item in self.controller.pending_labels()}
        self.assertEqual(labels, {"Birds", "Bells", "Lawn mower brush cutter and olive shaker"})
        self.assertEqual(self.controller.project.representatives, [])

    def test_resolve_label_creates_rep_and_alias(self):
        rec = self.controller.add_recording_from_file(self.dataset / "S-0001.wav", copy=False)
        sidecar.import_sidecar(self.controller, rec)
        rep = self.controller.resolve_label("Birds", "Птицы", new_class_name="Птицы")
        self.assertIsNotNone(rep)
        self.assertEqual(rep.class_id, "ptitsy")
        assigned = [m for m in self.controller.project.markings if m.representative_id == rep.id]
        self.assertEqual(len(assigned), 2)
        self.assertEqual(self.controller.project.aliases["birds"], rep.id)
        self.assertEqual(len(self.controller.project.unresolved_markings()), 3)

    def test_alias_makes_next_import_silent(self):
        rec = self.controller.add_recording_from_file(self.dataset / "S-0001.wav", copy=False)
        sidecar.import_sidecar(self.controller, rec)
        self.controller.resolve_label("Birds", "Птицы")
        other = self.dataset / "S-0002.wav"
        make_wav(other)
        (self.dataset / "S-0002.csv").write_text("class,start,end\nBirds,1.0,2.0\n", encoding="utf-8")
        rec2 = self.controller.add_recording_from_file(other, copy=False)
        sidecar.import_sidecar(self.controller, rec2)
        labels = {item["label"] for item in self.controller.pending_labels()}
        self.assertNotIn("Birds", labels)

    def test_representative_without_class_allowed(self):
        rec = self.controller.add_recording_from_file(self.dataset / "S-0001.wav", copy=False)
        sidecar.import_sidecar(self.controller, rec)
        rep = self.controller.resolve_label("Bells")
        self.assertEqual(rep.class_id, "")
        self.assertIn(rep.id, [r.id for r in self.controller.project.representatives_of("")])

    def test_snapshot_and_revert(self):
        rec = self.controller.add_recording_from_file(self.dataset / "S-0001.wav", copy=False)
        sidecar.import_sidecar(self.controller, rec)
        self.assertTrue(originals.has_original(self.controller, rec))
        for item in self.controller.pending_labels():
            self.controller.resolve_label(item["label"])
        self.controller.delete_markings([m.id for m in self.controller.project.markings_of(rec.id)])
        sidecar.sync_all(self.controller)
        self.assertEqual(self.controller.project.markings_of(rec.id), [])
        stats = self.controller.revert_to_original(rec.id)
        self.assertEqual(stats["added"], 5)
        marks = self.controller.project.markings_of(rec.id)
        self.assertAlmostEqual(marks[0].offset, 17.6)
        self.assertAlmostEqual(marks[3].onset, 49.36)

    def test_revert_is_undoable(self):
        rec = self.controller.add_recording_from_file(self.dataset / "S-0001.wav", copy=False)
        sidecar.import_sidecar(self.controller, rec)
        for item in self.controller.pending_labels():
            self.controller.resolve_label(item["label"])
        self.controller.delete_markings([m.id for m in self.controller.project.markings_of(rec.id)])
        self.controller.revert_to_original(rec.id)
        self.assertEqual(len(self.controller.project.markings_of(rec.id)), 5)
        self.controller.undo()
        self.assertEqual(self.controller.project.markings_of(rec.id), [])

    def test_original_survives_working_rewrite(self):
        rec = self.controller.add_recording_from_file(self.dataset / "S-0001.wav", copy=False)
        sidecar.import_sidecar(self.controller, rec)
        sidecar.sync_all(self.controller)
        text = originals.original_text(self.controller, rec)
        self.assertIn("class,start,end", text)
        self.assertIn("17.600", text)


if __name__ == "__main__":
    unittest.main()

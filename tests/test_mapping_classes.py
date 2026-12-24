# -*- coding: utf-8 -*-
"""Общий класс для нескольких меток, созданный во время сопоставления."""

import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from acustic.io import sidecar
from acustic.model.naming import slugify
from acustic.model.project import ProjectController

CSV = "class,start,end\ndog,0.5,1.5\ncat,2.0,3.0\ndog,3.5,4.0\n"


def make_wav(path, seconds=5.0, rate=8000):
    frames = int(seconds * rate)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes((np.sin(np.linspace(0, 200, frames)) * 5000).astype("<i2").tobytes())


class TestSharedClass(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.src = root / "data" / "a.wav"
        make_wav(self.src)
        (root / "data" / "a.csv").write_text(CSV, encoding="utf-8")
        self.controller = ProjectController()
        self.controller.create(root / "proj", demo=False)
        self.rec = self.controller.add_recording_from_file(self.src, copy=False)
        sidecar.import_sidecar(self.controller, self.rec)

    def tearDown(self):
        self._tmp.cleanup()

    def test_two_labels_share_created_class(self):
        existing = {c.id for c in self.controller.project.classes}
        class_id = slugify("Animals", existing, fallback="class")
        self.controller.add_class(class_id, "Animals")
        dog = self.controller.resolve_label("dog", "Dog", class_id=class_id)
        cat = self.controller.resolve_label("cat", "Cat", class_id=class_id)
        self.assertEqual(dog.class_id, class_id)
        self.assertEqual(cat.class_id, class_id)
        members = self.controller.project.representatives_of(class_id)
        self.assertEqual({r.name for r in members}, {"Dog", "Cat"})
        self.assertEqual(self.controller.project.unresolved_markings(), [])

    def test_groups_are_flat(self):
        self.controller.add_class("animals", "Animals")
        self.controller.add_class("pets", "Pets")
        rep = self.controller.resolve_label("dog", "Dog", class_id="pets")
        self.assertEqual(rep.class_id, "pets")
        self.assertIsNotNone(self.controller.project.find_class("animals"))
        self.assertEqual(self.controller.project.representatives_of("animals"), [])
        with self.assertRaises(TypeError):
            self.controller.add_class("bad", "Bad", "animals")

    def test_alias_still_silent_after_class_assignment(self):
        self.controller.add_class("animals", "Animals")
        dog = self.controller.resolve_label("dog", "Dog", class_id="animals")
        self.controller.resolve_label("cat", "Cat", class_id="animals")
        other = self.src.parent / "b.wav"
        make_wav(other)
        (self.src.parent / "b.csv").write_text("class,start,end\ndog,1.0,2.0\n", encoding="utf-8")
        rec2 = self.controller.add_recording_from_file(other, copy=False)
        sidecar.import_sidecar(self.controller, rec2)
        self.assertEqual(self.controller.pending_labels(), [])
        marks = self.controller.project.markings_of(rec2.id)
        self.assertEqual(len(marks), 1)
        self.assertEqual(marks[0].representative_id, dog.id)

    def test_unassigned_label_stays_pending(self):
        self.controller.add_class("animals", "Animals")
        self.controller.resolve_label("dog", "Dog", class_id="animals")
        labels = {item["label"] for item in self.controller.pending_labels()}
        self.assertEqual(labels, {"cat"})

    def test_second_file_with_new_label_asks_again(self):
        self.controller.add_class("animals", "Animals")
        self.controller.resolve_label("dog", "Dog", class_id="animals")
        self.controller.resolve_label("cat", "Cat", class_id="animals")
        other = self.src.parent / "c.wav"
        make_wav(other)
        (self.src.parent / "c.csv").write_text(
            "class,start,end\ndog,1.0,2.0\nwind,2.5,3.5\n", encoding="utf-8")
        rec3 = self.controller.add_recording_from_file(other, copy=False)
        sidecar.import_sidecar(self.controller, rec3)
        labels = {item["label"] for item in self.controller.pending_labels()}
        self.assertEqual(labels, {"wind"})


if __name__ == "__main__":
    unittest.main()

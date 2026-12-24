# -*- coding: utf-8 -*-
"""Регрессии по итогам аудита и доработок интерфейса/плана/синтеза."""
import csv
import json
import os
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path
from unittest import mock

import numpy as np

from acustic.model.project import ProjectController
from acustic.model.schema import (Project, ClassNode, Representative, Recording,
                                  Marking, Scenario, new_id, demo_project)
from acustic.io import annotations, sidecar, validate, exporter
from acustic.sampling.plan import build_plan, max_per_class_for_scenes
from acustic.sampling.space import t60_from_abs6, t60_from_absorption


def make_wav(path, seconds=1.0, rate=8000, amp=0.4):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    frames = int(seconds * rate)
    t = np.arange(frames) / float(rate)
    data = (amp * np.sin(2 * np.pi * 220 * t) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(data.tobytes())
    return path


def synthetic_project(groups=3, per_group=4, budget=48):
    p = Project(name="t")
    p.classes = [ClassNode("g{}".format(i), "Группа {}".format(i)) for i in range(groups)]
    rec = Recording("rec", "a.wav", duration_s=6.0, sample_rate=16000)
    p.recordings = [rec]
    for gi, group in enumerate(p.classes):
        for j in range(per_group):
            rid = "r{}_{}".format(gi, j)
            p.representatives.append(Representative(rid, "Класс {}-{}".format(gi, j), group.id))
            p.markings.append(Marking(new_id("mk"), rec.id, rid, 0.2, 2.0))
    p.scenarios = [Scenario("s_" + g.id, [g.id], 1.0, 0.0) for g in p.classes]
    for i in range(groups):
        for j in range(i + 1, groups):
            p.scenarios.append(Scenario("s_{}_{}".format(i, j),
                                        [p.classes[i].id, p.classes[j].id], 2.0, 0.5))
    p.sampling.budget = budget
    p.sampling.seed = 11
    p.sampling.scene_duration = 4.0
    p.room.rooms_count = 6
    return p


class TempCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()


class TestDataIntegrity(TempCase):
    def test_annotations_overwrite_without_duplicates(self):
        c = ProjectController()
        c.create(self.root / "p", demo=False)
        c.add_class("g", "Группа")
        rep = c.add_representative("Bird", "g")
        wav = make_wav(self.root / "src" / "S-0001.wav")
        rec = c.add_recording_from_file(wav, copy=True)
        c.add_marking(rec.id, rep.id, 0.1, 0.5)
        for _ in range(3):
            sidecar.sync_all(c)
        files = list((self.root / "p" / "annotations").glob("*.csv"))
        self.assertEqual(len(files), 1)
        self.assertNotIn("_2", files[0].name)

    def test_same_wav_names_in_different_collections_do_not_collide(self):
        c = ProjectController()
        c.create(self.root / "p", demo=False)
        c.add_class("g", "Группа")
        c.add_representative("A", "g")
        c.add_representative("B", "g")
        a = make_wav(self.root / "c1" / "S-0001.wav", seconds=2.0)
        b = make_wav(self.root / "c2" / "S-0001.wav", seconds=2.0)
        (self.root / "c1" / "S-0001.csv").write_text("class,start,end\nA,0.1,0.4\n", encoding="utf-8")
        (self.root / "c2" / "S-0001.csv").write_text("class,start,end\nB,1.0,1.5\n", encoding="utf-8")
        r1 = c.add_recording_from_file(a, copy=False)
        r2 = c.add_recording_from_file(b, copy=False)
        sidecar.import_sidecar(c, r1)
        sidecar.import_sidecar(c, r2)
        self.assertNotEqual(annotations.annotation_path(c, r1),
                            annotations.annotation_path(c, r2))
        sidecar.sync_all(c)
        self.assertEqual(len(list((self.root / "p" / "annotations").glob("*.csv"))), 2)
        # удаляем метки второй записи и перечитываем — не должны получить чужую метку A
        c.project.markings = [m for m in c.project.markings if m.recording_id != r2.id]
        c.save()
        sidecar.load_missing(c)
        labels = {m.label for m in c.project.markings_of(r2.id)}
        self.assertEqual(labels, {"B"})

    def test_undo_clears_plan_and_preserves_atomic_updates(self):
        c = ProjectController()
        c.create(self.root / "p", demo=False)
        c.add_class("a", "Alpha")
        c.project.plan = {"scenes": [{"id": "sc_0001"}]}
        c.project.coverage = {"scenes": 1}
        c.update_class("a", name="New")
        c.undo()
        self.assertEqual(c.project.find_class("a").name, "Alpha")
        self.assertEqual(c.project.plan, {})
        self.assertEqual(c.project.coverage, {})
        undo_before = len(c._undo)
        with self.assertRaises(ValueError):
            c.update_class("a", name="   ")
        self.assertEqual(c.project.find_class("a").name, "Alpha")
        self.assertEqual(len(c._undo), undo_before)

    def test_recordings_csv_keeps_collection(self):
        c = ProjectController()
        c.create(self.root / "p", demo=False)
        col = c.add_collection("Data", self.root / "data")
        from acustic.io import csvio
        wav = make_wav(self.root / "data" / "w.wav")
        r = c.add_recording_from_file(wav, copy=False, collection_id=col.id)
        self.assertEqual(r.collection_id, col.id)
        rows = csvio.recording_rows(c.project)
        text = csvio.csv_string(csvio.RECORDING_COLUMNS, rows)
        out = self.root / "recordings.csv"
        out.write_text(text, encoding="utf-8-sig")
        c2 = ProjectController()
        c2.create(self.root / "p2", demo=False)
        c2.add_collection("Data", self.root / "data")
        report = c2.check_csv("recordings", out)
        self.assertTrue(report.ok, report.errors)
        c2.apply_csv("recordings", report)
        imported = c2.project.recordings[0]
        self.assertEqual(imported.collection_id, "data")
        self.assertTrue(c2.resolve_recording_path(imported).is_file())

    def test_remove_first_collection_keeps_valid_reference(self):
        c = ProjectController()
        c.create(self.root / "p", demo=False)
        wav = make_wav(self.root / "p" / "assets" / "w.wav")
        r = c.add_recording_from_file(wav, copy=True)
        col2 = c.add_collection("Second", self.root / "p2")
        c.remove_collection(c.project.collections[0].id, with_recordings=False)
        self.assertIsNotNone(c.project.find_collection(r.collection_id))
        self.assertTrue(c.resolve_recording_path(r).is_file())

    def test_invalid_recordings_csv_rejected_and_apply_atomic(self):
        p = demo_project()
        table = type("T", (), {"header": ["recording_id", "file", "duration_s", "sample_rate"],
                               "rows": [{"recording_id": "r1", "file": "a.wav",
                                         "duration_s": "abc", "sample_rate": "44100"}]})()
        report = validate.validate_recordings(table, p)
        self.assertFalse(report.ok)
        table.rows = [{"recording_id": "r1", "file": "a.wav", "duration_s": "1.0",
                       "sample_rate": "44100"}]
        table.rows.append({"recording_id": "r2", "file": "b.wav", "duration_s": "2.0",
                           "sample_rate": "44100"})
        report = validate.validate_recordings(table, p)
        self.assertTrue(report.ok)
        base = len(p.recordings)
        validate.apply_recordings(p, table.rows)
        self.assertEqual(len(p.recordings), base + 2)
        self.assertEqual(len(p.collections), 1)

    def test_valid_states_roundtrip_csv(self):
        p = demo_project()
        rec = Recording("rec", "a.wav", duration_s=3.0)
        p.recordings.append(rec)
        p.representatives[0].class_id = ""
        p.markings.append(Marking("m1", "rec", "", 0.1, 0.5, label="Unknown"))
        from acustic.io import csvio
        self.assertTrue(validate.validate_representatives(
            csvio.read_table(csvio.write_table(self.root / "r.csv", csvio.REPRESENTATIVE_COLUMNS,
                                              csvio.representative_rows(p))), p).ok)
        rep_rows = csvio.write_table(self.root / "r2.csv", csvio.REPRESENTATIVE_COLUMNS,
                                     csvio.representative_rows(p))
        mark_rows = csvio.write_table(self.root / "m2.csv", csvio.MARKING_COLUMNS,
                                      csvio.marking_rows(p))
        rr = validate.validate_markings(csvio.read_table(mark_rows), p)
        self.assertTrue(rr.ok, rr.errors)

    def test_markings_validation_confidence_zero_and_alias(self):
        p = demo_project()
        p.recordings.append(Recording("rec", "a.wav", duration_s=3.0))
        p.classes[0].aliases = "Певчие"
        p.aliases["певчие"] = "ak102"
        table = type("T", (), {"header": ["recording_id", "representative_id", "label",
                                          "onset", "offset", "confidence", "source"],
                               "rows": [{"recording_id": "rec", "representative_id": "АК-102",
                                         "label": "", "onset": "0.1", "offset": "0.4",
                                         "confidence": "0", "source": "manual"}]})()
        report = validate.validate_markings(table, p)
        self.assertTrue(report.ok, report.errors)
        validate.apply_markings(p, table.rows)
        mark = p.markings[-1]
        self.assertEqual(mark.confidence, 0.0)
        self.assertEqual(mark.representative_id, "ak102")
        self.assertEqual(mark.label, "АК-102")


class TestPlanAndRender(TempCase):
    def test_plan_budget_overlap_splits_rooms_mic_snr(self):
        p = synthetic_project()
        res = build_plan(p)
        scenes = res["scenes"]
        self.assertEqual(len(scenes), p.sampling.budget)
        cov = res["coverage"]
        self.assertEqual(cov["split_missing"], [])
        self.assertEqual(sum(cov["split_scenes"].values()), len(scenes))
        # overlap и последовательный onset
        mix = next(s for s in scenes if len(s["sources"]) == 2)
        for sc in scenes:
            for src in sc["sources"]:
                self.assertLessEqual(src["offset"], sc["duration"] + 1e-9)
                self.assertGreaterEqual(src["offset"], src["onset"])
                self.assertIn("snr_db", src)
            if len(sc["sources"]) >= 2:
                self.assertGreaterEqual(sc["sources"][1]["onset"], sc["sources"][0]["onset"])
        # комнаты видят разные группы, а не одну и ту же смесь
        by_room = {}
        for scene in scenes:
            by_room.setdefault(scene["room"]["id"], set()).update(scene["classes"])
        self.assertGreater(max(len(v) for v in by_room.values()), 1)
        # микрофон не прибит к центру
        centers = 0
        for scene in scenes:
            dims = scene["room"]["dims"]
            if (abs(scene["mic_anchor"][0] - dims[0] / 2.0) < 1e-6 and
                    abs(scene["mic_anchor"][1] - dims[1] / 2.0) < 1e-6):
                centers += 1
        self.assertLess(centers, len(scenes))
        # T60 взвешен по площадям
        dims = [10.0, 8.0, 2.6]
        abs6 = [0.4, 0.4, 0.4, 0.4, 0.1, 0.5]
        expected = 0.161 * (10 * 8 * 2.6) / (2 * (10 * 8 + 10 * 2.6 + 8 * 2.6)
                                             * ((2 * 8 * 2.6 * 0.4 + 2 * 10 * 2.6 * 0.4
                                                 + 10 * 8 * 0.1 + 10 * 8 * 0.5)
                                                / (2 * (10 * 8 + 10 * 2.6 + 8 * 2.6))))
        self.assertAlmostEqual(t60_from_abs6(dims, abs6), expected, places=9)

    def test_exact_power_max_per_class(self):
        self.assertEqual(max_per_class_for_scenes(216, 3), 6)
        self.assertEqual(max_per_class_for_scenes(1000, 3), 10)

    def test_render_channels_snr_events_and_ir_length(self):
        from acustic.synth import render, registry
        c = ProjectController()
        c.create(self.root / "rp", demo=False)
        c.add_class("g1", "G1")
        c.add_class("g2", "G2")
        r1 = c.add_representative("A", "g1")
        r2 = c.add_representative("B", "g2")
        wav = make_wav(self.root / "src" / "a.wav", seconds=2.0, rate=16000)
        rec = c.add_recording_from_file(wav, copy=False)
        c.add_marking(rec.id, r1.id, 0.0, 1.5)
        c.add_marking(rec.id, r2.id, 0.0, 1.5)
        scene = {
            "id": "sc_t", "classes": ["g1", "g2"], "split": "train", "duration": 2.0,
            "seed": 3, "snr": 20.0, "mic_anchor": [1.2, 1.4, 1.1],
            "room": {"dims": [4.0, 4.0, 2.6], "reflect": 0.5, "abs6": [0.5] * 6,
                     "t60": 0.3, "motion": "static", "held_out": False},
            "sources": [
                {"representative_id": r1.id, "class_id": "g1", "recording_id": rec.id,
                 "onset": 0.1, "offset": 0.9, "clip_onset": 0.0, "gain_db": 0.0,
                 "snr_db": 10.0, "path": [[1.5, 1.4, 1.1]], "motion": "static"},
                {"representative_id": r2.id, "class_id": "g2", "recording_id": rec.id,
                 "onset": 0.8, "offset": 1.6, "clip_onset": 0.0, "gain_db": 0.0,
                 "snr_db": 30.0, "path": [[2.5, 2.4, 1.3]], "motion": "static"},
            ],
        }
        eng = registry.get("ism_custom")
        cfg = {"sample_rate": 8000, "ir_duration": 0.25, "time_step": 0.1,
               "mic_radius": 0.05, "motion_segments": 1, "gain_db": 0.0,
               "engine_params": {"max_order": 1},
               "mic_array": {"positions": [[0.03, 0, 0], [-0.03, 0, 0], [0, 0.03, 0],
                                           [0, -0.03, 0], [0, 0, 0.03], [0, 0, -0.03]],
                             "direction": [1, 0, 0], "anchor": [1.2, 1.4, 1.1],
                             "scale": 1.0}}
        res = render.SceneRenderer(c, eng, cfg).render(scene)
        self.assertEqual(len(res["channels"]), 6)
        ev = self.root / "ev.csv"
        render.write_events_csv(ev, scene, 0.1, 8000, {r1.id: "A", r2.id: "B"})
        with ev.open(encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(list(rows[0].keys()), render.EVENT_COLUMNS)
        self.assertNotIn("active", rows[0])
        self.assertTrue(all(0.1 <= float(r["t"]) < 1.6 for r in rows))
        # IR ровно запрошенной длины
        room = {"dims": [4.0, 4.0, 2.6], "abs6": [0.5] * 6, "reflect": 0.5}
        mics = render.mic_positions([2, 2, 1.3], 0.05)
        irs = eng.ir(room, [[1.5, 1.5, 1.3]], mics, 8000,
                     {"rir_duration": 0.25, "max_order": 1})
        self.assertTrue(all(len(ir) == 2000 for ir in irs))

    def test_split_folders_and_export_no_mic1(self):
        c = ProjectController()
        p = synthetic_project()
        p.name = "t"
        c.project = p
        c.folder = self.root / "proj"
        from acustic.synth import render
        from acustic.synth.wavwrite import write_wav
        scene = p.plan.get("scenes") if p.plan else build_plan(p)["scenes"]
        p.plan = {"scenes": scene}
        c.ensure_collections()
        c.save()
        for part in ("train", "val", "test"):
            candidate = next(s for s in p.plan["scenes"] if s["split"] == part)
            out = render.renders_dir(c, "ism_custom", part)
            write_wav(out / (candidate["id"] + ".wav"),
                      [np.zeros(800, dtype=np.float32)] * 2, 8000)
            (out / (candidate["id"] + ".csv")).write_text("t,x\n", encoding="utf-8")
            (out / (candidate["id"] + "_mic1.wav")).write_bytes(b"old")
        render.rebuild_index(c)
        self.assertTrue((self.root / "proj" / "exports" / "scenes.csv").is_file())
        target = self.root / "proj" / "exports" / "out.zip"
        exporter.build_zip(c, dict(exporter.DEFAULT_SELECTION), target)
        with zipfile.ZipFile(target) as zf:
            names = zf.namelist()
        self.assertFalse(any("_mic1" in n for n in names))
        for part in ("train", "val", "test"):
            self.assertTrue(any(name.startswith("renders/ism_custom/{}/".format(part))
                                for name in names), names)
        data = json.loads((self.root / "proj" / "exports" / "dataset.json").read_text(encoding="utf-8"))
        self.assertNotIn("active", data["event_columns"])
        self.assertEqual(data["split_folders"], ["train", "val", "test"])


class TestEngineRegistry(unittest.TestCase):
    def test_all_engines_registered_and_registry_works(self):
        from acustic.synth import registry
        ids = {e.id for e in registry.engines()}
        self.assertEqual(ids, {"pyroom", "gpurir", "ism_custom", "ism_custom_gpu"})
        for e in registry.engines():
            if not e.available():
                self.assertTrue(e.reason.strip())
        pyroom = registry.get("pyroom")
        try:
            import pyroomacoustics  # noqa: F401
            present = True
        except Exception:
            present = False
        self.assertEqual(pyroom.available(), present)


if __name__ == "__main__":
    unittest.main()

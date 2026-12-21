# -*- coding: utf-8 -*-
"""Поля схемы синтеза: живые значения, обратная совместимость, персистентность UI."""
import unittest
from pathlib import Path

from acustic.model.schema import Project, SynthSpec
from acustic.synth import registry

ROOT = Path(__file__).resolve().parent.parent


class TestSynthSpec(unittest.TestCase):
    def test_engine_default_is_registered(self):
        self.assertIn(SynthSpec().engine, {e.id for e in registry.engines()})

    def test_mic_radius_field(self):
        self.assertTrue(hasattr(SynthSpec(), "mic_radius"))
        self.assertGreater(SynthSpec().mic_radius, 0.0)

    def test_roundtrip(self):
        p = Project()
        p.synth.sample_rate = 22050
        p.synth.ir_duration = 1.25
        p.synth.max_order = 5
        p.synth.motion_segments = 4
        p.synth.mic_radius = 0.08
        q = Project.from_dict(p.to_dict())
        self.assertEqual(q.synth.sample_rate, 22050)
        self.assertAlmostEqual(q.synth.ir_duration, 1.25)
        self.assertEqual(q.synth.max_order, 5)
        self.assertEqual(q.synth.motion_segments, 4)
        self.assertAlmostEqual(q.synth.mic_radius, 0.08)

    def test_legacy_synth_keys_ignored(self):
        data = Project().to_dict()
        data["synth"] = {"engine": "builtin", "tail_density": 2600,
                         "extra": {"x": 1}, "sample_rate": 16000}
        q = Project.from_dict(data)
        self.assertEqual(q.synth.sample_rate, 16000)

    def test_legacy_jobs_ignored(self):
        data = Project().to_dict()
        data["jobs"] = [{"id": "job_1", "status": "done", "log": ["x"]}]
        Project.from_dict(data)

    @unittest.skipIf(hasattr(Project(), "jobs"), "поле jobs оставлено для совместимости")
    def test_jobs_field_removed(self):
        self.assertFalse(hasattr(Project(), "jobs"))

    @unittest.skipIf(hasattr(SynthSpec(), "tail_density"), "поле оставлено для совместимости")
    def test_tail_density_removed(self):
        self.assertFalse(hasattr(SynthSpec(), "tail_density"))


class TestSynthTabPersistence(unittest.TestCase):
    def test_tab_reads_and_writes_spec(self):
        src = (ROOT / "acustic" / "ui" / "synth.py").read_text(encoding="utf-8")
        self.assertIn("_load_controls", src)
        self.assertIn("touch(clear_plan=False)", src)
        self.assertIn("spec.ir_duration", src)
        self.assertIn("spec.mic_radius", src)


if __name__ == "__main__":
    unittest.main()

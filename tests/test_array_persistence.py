# -*- coding: utf-8 -*-
"""Массивы переживают сохранение проекта; правки fix33 не сломали рендер."""
import ast
import unittest
from pathlib import Path

from acustic.model.schema import MicArraySpec, Project
from acustic.synth.arrays import spec_from_project

ROOT = Path(__file__).resolve().parent.parent


class TestArrayPersistence(unittest.TestCase):
    def test_arrays_roundtrip(self):
        p = Project()
        p.mic_arrays.append(MicArraySpec("arr1", "Мой массив",
                                         [[0.0, 0.0, 0.0], [0.05, 0.0, 0.0]],
                                         [0.0, 1.0, 0.0], [1.0, 2.0, 3.0]))
        q = Project.from_dict(p.to_dict())
        self.assertEqual(len(q.mic_arrays), 1)
        self.assertEqual(q.mic_arrays[0].id, "arr1")
        self.assertEqual(q.mic_arrays[0].name, "Мой массив")
        self.assertEqual(q.mic_arrays[0].direction, [0.0, 1.0, 0.0])
        self.assertEqual(q.mic_arrays[0].anchor, [1.0, 2.0, 3.0])
        self.assertEqual(len(q.mic_arrays[0].positions), 2)

    def test_synth_array_fields_roundtrip(self):
        p = Project()
        p.synth.mic_array_id = "arr1"
        p.synth.mic_scale = 2.5
        p.synth.sample_rate = 32000
        q = Project.from_dict(p.to_dict())
        self.assertEqual(q.synth.mic_array_id, "arr1")
        self.assertAlmostEqual(q.synth.mic_scale, 2.5)
        self.assertEqual(q.synth.sample_rate, 32000)

    def test_spec_from_project_uses_custom(self):
        p = Project()
        p.mic_arrays.append(MicArraySpec("arr1", "Мой", [[0, 0, 0], [0.1, 0, 0]],
                                         [0, 0, 1], []))
        spec = spec_from_project(p, "arr1", 3.0)
        self.assertEqual(spec["name"], "Мой")
        self.assertEqual(spec["direction"], [0, 0, 1])
        self.assertAlmostEqual(spec["scale"], 3.0)

    def test_spec_falls_back_to_preset(self):
        spec = spec_from_project(Project(), "нет-такого", 1.0)
        self.assertEqual(len(spec["positions"]), 4)


class TestRenderIntegrity(unittest.TestCase):
    def test_center_defined_in_render(self):
        tree = ast.parse((ROOT / "acustic" / "synth" / "render.py")
                         .read_text(encoding="utf-8"))
        fn = None
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "SceneRenderer":
                fn = next((m for m in node.body
                           if isinstance(m, ast.FunctionDef) and m.name == "render"), None)
        self.assertIsNotNone(fn)
        assigned = {n.id for n in ast.walk(fn)
                    if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        self.assertIn("mics", assigned)
        self.assertIn("num_mics", assigned)

    def test_array_setup_present(self):
        from acustic.synth import render
        self.assertTrue(hasattr(render, "array_setup"))
        scene = {"room": {"dims": [4.0, 4.0, 3.0]}}
        mics, anchor, spec = render.array_setup(scene, {})
        self.assertEqual(len(mics), 4)
        self.assertEqual(anchor, [2.0, 2.0, 1.5])
        self.assertIsNone(spec)

    def test_array_setup_custom_anchor(self):
        from acustic.synth import render
        scene = {"room": {"dims": [4.0, 4.0, 3.0]}}
        cfg = {"mic_array": {"positions": [[0, 0, 0], [0.1, 0, 0]],
                             "anchor": [1.0, 1.0, 1.0], "direction": [1, 0, 0],
                             "scale": 1.0}}
        mics, anchor, _spec = render.array_setup(scene, cfg)
        self.assertEqual(anchor, [1.0, 1.0, 1.0])
        self.assertAlmostEqual(mics[1][0], 1.1, places=6)


class TestDialogSource(unittest.TestCase):
    def test_copy_preserves_direction_and_anchor(self):
        text = (ROOT / "acustic" / "ui" / "array_dialog.py").read_text(encoding="utf-8")
        self.assertIn("direction = list(spec.direction or FORWARD)", text)
        self.assertIn("anchor = list(spec.anchor or [])", text)
        self.assertIn("yes_no", text)


if __name__ == "__main__":
    unittest.main()

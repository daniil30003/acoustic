# -*- coding: utf-8 -*-
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from acustic.model.project import ProjectController
from acustic.synth import registry
from acustic.synth.builtin import BuiltinIsmEngine
from acustic.synth.render import SceneRenderer, write_events_csv
from acustic.synth.wavwrite import write_wav
from acustic.sampling.plan import build_plan


def make_wav(path, seconds=0.6, rate=16000):
    frames = int(seconds * rate)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes((np.sin(np.linspace(0, 200, frames)) * 8000).astype("<i2").tobytes())


class TestRegistry(unittest.TestCase):
    def test_builtin_available(self):
        self.assertTrue(registry.get("builtin").available())

    def test_gpu_stubs_unavailable_with_reason(self):
        for engine_id in ("gpurir", "ism_cupy"):
            engine = registry.get(engine_id)
            self.assertFalse(engine.available())
            self.assertTrue(engine.reason)


class TestBuiltinIr(unittest.TestCase):
    def test_ir_shape_and_decay(self):
        engine = BuiltinIsmEngine()
        room = {"dims": [6.0, 5.0, 3.0], "abs6": [0.2] * 6}
        ir = engine.impulse_response([1.0, 1.0, 1.5], [3.0, 2.5, 1.5], room, 16000, 0.8,
                                     {"max_order": 2, "tail_density": 1500, "seed": 3})
        self.assertEqual(ir.shape[0], int(0.8 * 16000))
        first = float(np.sum(np.abs(ir[: len(ir) // 2])))
        second = float(np.sum(np.abs(ir[len(ir) // 2:])))
        self.assertGreater(first, second)


class TestRender(unittest.TestCase):
    def test_render_scene_writes_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "src.wav"
            make_wav(src)
            controller = ProjectController()
            controller.create(root / "proj", demo=False)
            controller.add_class("voice", "Голоса")
            rep = controller.add_representative("Мужской голос", "voice")
            rec = controller.add_recording_from_file(src)
            controller.add_marking(rec.id, rep.id, 0.0, 0.5)
            controller.project.sampling.budget = 2
            controller.project.sampling.scene_duration = 1.0
            from acustic.model.schema import Scenario
            controller.project.scenarios = [Scenario("s_voice", ["voice"], 1.0)]
            plan = build_plan(controller.project)
            controller.project.plan = plan
            scene = plan["scenes"][0]

            engine = registry.get("builtin")
            cfg = {"sample_rate": 16000, "ir_duration": 0.4, "gain_db": -3.0,
                   "noise_db": -60.0, "mic_radius": 0.05, "motion_segments": 1,
                   "engine_params": {"max_order": 1, "tail_density": 800}}
            renderer = SceneRenderer(controller, engine, cfg)
            result = renderer.render(scene)
            self.assertEqual(len(result["channels"]), 4)
            self.assertTrue(any(float(np.max(np.abs(ch))) > 0 for ch in result["channels"]))

            out = root / "out.wav"
            write_wav(out, result["channels"], result["sample_rate"])
            with wave.open(str(out), "rb") as wf:
                self.assertEqual(wf.getnchannels(), 4)

            events = root / "events.csv"
            write_events_csv(events, scene)
            self.assertIn("representative_id", events.read_text(encoding="utf-8-sig"))


if __name__ == "__main__":
    unittest.main()

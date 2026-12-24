# -*- coding: utf-8 -*-
"""UI-регрессии: перерисовка волны, ручные доли сплитов, гейтинг вкладок, план в синтезе."""
import os
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from acustic.qt import QtWidgets
from acustic.model.project import ProjectController
from acustic.sampling.plan import build_plan
from acustic.ui import theme
from acustic.ui.main_window import MainWindow
from acustic.ui.waveform import WaveformView

_APP = None


def app():
    global _APP
    if _APP is None:
        _APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    return _APP


class UiRegressionBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app()
        theme.apply(app(), "light")

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.controller = ProjectController()
        self.controller.create(self.root / "proj", demo=False)

    def tearDown(self):
        self._tmp.cleanup()


class TestWaveformRedraw(UiRegressionBase):
    def test_same_duration_new_audio_redraws(self):
        view = WaveformView()
        view.resize(800, 300)
        view.show()
        app().processEvents()
        view.set_audio(np.full(32000, 0.2, dtype=np.float32), 16000, 2.0)
        app().processEvents()
        first = float(np.max(np.abs(view._curve_max.getData()[1])))
        view.set_audio(np.full(32000, 0.8, dtype=np.float32), 16000, 2.0)
        app().processEvents()
        second = float(np.max(np.abs(view._curve_max.getData()[1])))
        self.assertAlmostEqual(first, 0.2, places=2)
        self.assertGreater(second, 0.7)
        view.clear_audio()
        view.set_audio(np.full(32000, 0.5, dtype=np.float32), 16000, 2.0)
        app().processEvents()
        third = float(np.max(np.abs(view._curve_max.getData()[1])))
        self.assertGreater(third, 0.4)
        view.close()


class TestWindowFlow(UiRegressionBase):
    def _window(self):
        return MainWindow(self.controller, {"last_project": str(self.controller.folder)})

    def test_gating_tabs_until_plan_and_single_folder_button(self):
        win = self._window()
        self.assertFalse(win.tabs.isTabEnabled(win.tabs.indexOf(win.synth_tab)))
        self.assertFalse(win.tabs.isTabEnabled(win.tabs.indexOf(win.export_tab)))
        self.assertTrue(win.tabs.isTabEnabled(win.tabs.indexOf(win.sampling_tab)))
        self.assertFalse(win.sampling_tab.btn_plan.isEnabled())
        self.assertFalse(hasattr(win.marking_tab, "btn_add_folder"))
        self.assertEqual(win.marking_tab.btn_add_collection.text(), "Добавить папку…")
        # создаём данные и смеси
        c = self.controller
        c.add_class("g", "Группа")
        rep = c.add_representative("A", "g")
        wav = self.root / "a.wav"
        with wave.open(str(wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(8000)
            wf.writeframes(b"\0\0" * 8000)
        rec = c.add_recording_from_file(wav, copy=False)
        c.add_marking(rec.id, rep.id, 0.0, 0.5)
        from acustic.model.schema import Scenario
        c.project.scenarios = [Scenario("s1", ["g"], 1.0, 0.0)]
        c.project.room.rooms_count = 2
        c.project.sampling.budget = 20
        c.project.plan = build_plan(c.project)
        c.project.coverage = c.project.plan["coverage"]
        c.save()
        win._refresh()
        self.assertTrue(win.tabs.isTabEnabled(win.tabs.indexOf(win.synth_tab)))
        self.assertTrue(win.tabs.isTabEnabled(win.tabs.indexOf(win.export_tab)))
        self.assertTrue(win.sampling_tab.btn_plan.isEnabled())
        self.assertFalse(hasattr(win.sampling_tab, "plan_table"))
        self.assertEqual(win.synth_tab.plan_table.rowCount(), len(c.project.plan["scenes"]))
        win.close()

    def test_synth_time_step_per_engine_and_manual_rate(self):
        c = self.controller
        c.add_class("g", "Группа")
        rep = c.add_representative("A", "g")
        wav = self.root / "a.wav"
        with wave.open(str(wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(8000)
            wf.writeframes(b"\0\0" * 8000)
        rec = c.add_recording_from_file(wav, copy=False)
        c.add_marking(rec.id, rep.id, 0.0, 0.5)
        win = self._window()
        tab = win.synth_tab
        tab.spin_time_step.setValue(0.2)
        tab.rate_combo.setEditText("11025")
        tab._on_param_changed()
        c.save()
        reloaded = ProjectController()
        reloaded.open(self.controller.folder)
        self.assertAlmostEqual(reloaded.project.synth.time_step, 0.2)
        self.assertEqual(reloaded.project.synth.sample_rate, 11025)
        self.assertIsInstance(reloaded.project.synth.per_engine, dict)
        self.assertIn(tab.engine_combo.currentData(), reloaded.project.synth.per_engine)
        win.close()

    def test_manual_split_spins_change_project(self):
        win = self._window()
        win.sampling_tab.split_spins["val"].setValue(20)
        app().processEvents()
        sp = self.controller.project.sampling
        self.assertAlmostEqual(sp.split_val, 0.2, places=2)
        self.assertAlmostEqual(sp.split_train + sp.split_val + sp.split_test, 1.0, places=5)
        win.close()


if __name__ == "__main__":
    unittest.main()

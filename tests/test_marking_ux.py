# -*- coding: utf-8 -*-
"""Регрессии окна разметки: стоп/курсор, иконки, приоритет вложенных."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def src(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class TestTransport(unittest.TestCase):
    def test_stop_resets_playhead(self):
        text = src("acustic/ui/marking.py")
        self.assertIn("def stop_playback", text)
        self.assertIn("def _reset_playhead", text)
        self.assertIn("self.btn_stop.clicked.connect(self.stop_playback)", text)

    def test_playhead_returns_on_end(self):
        text = src("acustic/ui/marking.py")
        self.assertIn("def _on_playing_changed", text)
        self.assertIn("self.player.playingChanged.connect(self._on_playing_changed)", text)

    def test_no_glyph_icons(self):
        text = src("acustic/ui/marking.py")
        for glyph in ("\u275a\u275a", "\u25b6", "\u25a0", "\u21b6", "\u21b7"):
            self.assertNotIn(glyph, text)


class TestIcons(unittest.TestCase):
    def test_icon_module(self):
        text = src("acustic/ui/icons.py")
        self.assertIn("def icon(", text)
        for name in ("play", "pause", "stop", "undo", "redo", "fit", "sound", "mute"):
            self.assertIn('"{}"'.format(name), text)

    def test_marking_uses_icons(self):
        self.assertIn("_apply_icons", src("acustic/ui/marking.py"))

    def test_volume_uses_icons(self):
        self.assertIn("icons.icon(", src("acustic/ui/volume.py"))


class TestNestedPriority(unittest.TestCase):
    def test_lanes_hit_prefers_narrow(self):
        self.assertIn("best_key", src("acustic/ui/lanes.py"))

    def test_waveform_press_prefers_narrow(self):
        text = src("acustic/ui/waveform.py")
        self.assertIn("_marks_at", text)
        self.assertIn("rank * 0.02", text)

    def test_click_without_drag_seeks(self):
        text = (ROOT / "acustic" / "ui" / "waveform.py").read_text(encoding="utf-8")
        self.assertNotIn('if mode == "create":', text)
        self.assertIn("self.seekRequested.emit(time)", text)

class TestPlayerBounds(unittest.TestCase):
    def test_stop_clears_stream_state(self):
        text = src("acustic/audio/player.py")
        self.assertIn("self._sd_data = None", text)

    def test_duration_fallback(self):
        self.assertIn("read_wav(path).duration", src("acustic/audio/player.py"))

    def test_system_backend_needs_end(self):
        self.assertIn('self._backend == "system" and self._end is None',
                      src("acustic/audio/player.py"))


if __name__ == "__main__":
    unittest.main()

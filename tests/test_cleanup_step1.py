# -*- coding: utf-8 -*-
"""Регрессионные проверки чистки (шаг 1)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EMOJI_RE = re.compile("[\u26A0\u2705\uFE0F\U0001F300-\U0001FAFF]")


def text(rel):
    p = ROOT / rel
    return p.read_text(encoding="utf-8") if p.is_file() else ""


class TestCleanup(unittest.TestCase):
    def test_no_emoji_in_sources(self):
        dirs = ["acustic", "simulators", "scene", "precomputation", "core", "ism_custom"]
        offenders = []
        for d in dirs:
            for p in (ROOT / d).rglob("*.py"):
                if EMOJI_RE.search(p.read_text(encoding="utf-8", errors="replace")):
                    offenders.append(p.relative_to(ROOT).as_posix())
        self.assertEqual(offenders, [])

    def test_neutral_engine_title(self):
        self.assertNotIn("твоя", text("acustic/synth/engines.py").lower())

    def test_synth_tab_clean(self):
        t = text("acustic/ui/synth.py")
        self.assertNotIn("spin_tail", t)
        self.assertNotIn("_scenes_count_rows", t)
        self.assertNotIn("Твои", t)

    def test_single_summary_tab(self):
        self.assertEqual(text("acustic/ui/main_window.py").count(
            'self.tabs.addTab(self.info, "Сводка")'), 1)

    def test_no_dead_or_true(self):
        self.assertNotIn("or True", text("acustic/model/project.py"))

    def test_single_relink(self):
        self.assertEqual(text("acustic/ui/marking.py").count("def relink_collection"), 1)

    def test_no_palette_const_in_tree(self):
        self.assertNotIn("PALETTE =", text("acustic/ui/tree.py"))

    def test_dead_files_gone(self):
        for rel in ["acustic/worker.py", "acustic/synth/base.py", "acustic/synth/builtin.py",
                    "acustic/synth/gpu_stubs.py", "acustic/synth/ism_adapter.py",
                    "acustic/synth/pra_adapter.py", "acustic/ui/synth_wavwrite.py",
                    "precomputation/precomputer_batch.py", "audio/audio_builder.py",
                    "audio/audio_loader.py", "tracing/online_tracer.py",
                    "docs/comparison_results.txt", "tools/bench_report.json",
                    "tools/bench_report.txt", "input/input.wav",
                    "exports/bench/report.md"]:
            self.assertFalse((ROOT / rel).exists(), rel)
        self.assertFalse((ROOT / ".fix_backups").exists(), ".fix_backups")


if __name__ == "__main__":
    unittest.main()

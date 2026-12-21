# -*- coding: utf-8 -*-
"""Каждый подключаемый сигнал обязан быть объявлен в виджете-источнике."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def src(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def declared(text):
    return set(re.findall(r"^    (\w+) = Signal\(", text, re.M))


class TestSignalWiring(unittest.TestCase):
    def setUp(self):
        self.marking = src("acustic/ui/marking.py")

    def test_lanes_signals_declared(self):
        used = set(re.findall(r"self\.lanes\.(\w+)\.connect", self.marking))
        missing = used - declared(src("acustic/ui/lanes.py"))
        self.assertEqual(missing, set(), "нет объявлений сигналов LaneStack")

    def test_wave_signals_declared(self):
        used = set(re.findall(r"self\.wave\.(\w+)\.connect", self.marking))
        self.assertEqual(used - declared(src("acustic/ui/waveform.py")), set())

    def test_overview_signals_declared(self):
        used = set(re.findall(r"self\.overview\.(\w+)\.connect", self.marking))
        self.assertEqual(used - declared(src("acustic/ui/overview.py")), set())


if __name__ == "__main__":
    unittest.main()

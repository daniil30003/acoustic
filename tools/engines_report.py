#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Печатает статус всех движков без интерфейса."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from acustic.synth import registry

for engine in registry.reload():
    print("{:8s} | доступен: {} | {}".format(
        engine.id, "да" if engine.available() else "нет",
        engine.describe() if engine.available() else engine.reason))

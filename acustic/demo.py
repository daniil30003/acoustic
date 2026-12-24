# -*- coding: utf-8 -*-
"""Встроенный демонстрационный проект на примере «Образцы».

Копирует WAV/CSV из demo_assets в отдельную папку проекта, создаёт группы,
классы, разметку, смеси и сразу собирает план — можно переходить к синтезу.
"""

import shutil
import sys
from pathlib import Path

from .model.schema import Scenario
from .sampling.plan import build_plan
from .io import sidecar


GROUPS = [
    ("demo_transport", "Транспорт", ["Train", "Vehicle pass-by", "Jet aircrafts"]),
    ("demo_living", "Люди и животные", ["Voices", "Dog barkings and howlings", "Birds"]),
    ("demo_signals", "Сигналы", ["Bells", "Sirens and alarms"]),
    ("demo_home", "Техника", ["Lawn mower brush cutter and olive shaker"]),
]


def demo_assets_dir():
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidate = Path(sys._MEIPASS) / "demo_assets"
        if candidate.is_dir():
            return candidate
    return Path(__file__).resolve().parent.parent / "demo_assets"


def _persistent_user_folder():
    home = Path.home()
    docs = home / "Documents"
    base = docs if docs.is_dir() else home
    return base / "acustic_demo"


def _writable(path):
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write_probe"
        probe.write_bytes(b"ok")
        probe.unlink()
        return True
    except OSError:
        return False


def demo_project_dir():
    """Каталог демо-проекта: внутри репозитория, вне его — только если он недоступен.

    В собранном приложении каталог рядом с исполняемым файлом временный,
    поэтому там демо остаётся в домашней папке пользователя.
    """
    if getattr(sys, "frozen", False):
        return _persistent_user_folder()
    candidate = Path(__file__).resolve().parent.parent / "demo"
    if _writable(candidate):
        return candidate
    return _persistent_user_folder()


def default_demo_folder():
    base = demo_project_dir()
    candidate = base
    if candidate.is_dir() and not (candidate / "project.json").is_file() and any(candidate.iterdir()):
        index = 2
        while True:
            alt = base.parent / "{}_{}".format(base.name, index)
            if not alt.exists():
                return alt
            index += 1
    return candidate


def create_demo_project(controller, folder=None):
    source = demo_assets_dir()
    if not source.is_dir():
        raise RuntimeError("Встроенный пример не найден: " + str(source))
    target = Path(folder) if folder else default_demo_folder()
    if (target / "project.json").is_file():
        controller.open(target)
        return controller.project
    if target.exists() and any(target.iterdir()):
        raise RuntimeError("Папка для демо-проекта не пуста: " + str(target))
    controller.create(target, name="Демо: Образцы", demo=False)
    project = controller.project
    for group_id, group_name, _classes in GROUPS:
        controller.add_class(group_id, group_name)
    class_to_group = {}
    for group_id, _group_name, classes in GROUPS:
        for name in classes:
            rep = controller.add_representative(name, group_id)
            class_to_group[name] = group_id
    for wav in sorted(source.glob("S-*.wav")):
        rec = controller.add_recording_from_file(wav, copy=True)
        if rec is not None:
            sidecar.import_sidecar(controller, rec, source="import")
    groups = [g[0] for g in GROUPS]
    scenarios = []
    for gid in groups:
        scenarios.append(Scenario("demo_" + gid, [gid], 1.0, 0.0))
    for i in range(len(groups)):
        for j in range(i + 1, len(groups)):
            scenarios.append(Scenario("demo_{}_{}".format(groups[i], groups[j]),
                                      [groups[i], groups[j]], 2.0, 0.5))
    project.scenarios = scenarios
    project.sampling.budget = 80
    project.sampling.scene_duration = 4.0
    project.sampling.allow_triples = False
    project.sampling.max_polyphony = 2
    project.room.rooms_count = 6
    project.synth.engine = "pyroom"
    project.synth.sample_rate = 16000
    project.synth.ir_duration = 0.8
    project.synth.motion_segments = 2
    project.synth.time_step = 0.05
    result = build_plan(project)
    project.plan = result
    project.coverage = result.get("coverage", {})
    controller.save()
    return project

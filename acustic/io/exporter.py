# -*- coding: utf-8 -*-
"""Сборка архива датасета. Рендеры берутся с диска, включая папки движков."""

import json
import zipfile
from datetime import datetime
from pathlib import Path

from . import csvio

COMPONENTS = [
    ("taxonomy", "taxonomy.csv", "иерархия классов"),
    ("representatives", "representatives.csv", "представители классов"),
    ("recordings", "recordings.csv", "WAV-записи"),
    ("markings", "markings.csv", "разметка записей"),
    ("scenes", "scenes.csv", "сцены: комната, поглощение, SNR, движок"),
    ("dataset", "dataset.json", "микрофоны, единицы, формат колонок"),
    ("coverage", "coverage_report.json", "достигнутое покрытие выборки"),
    ("coverage_text", "coverage.txt", "отчёт о покрытии простыми словами"),
    ("project", "project.json", "полный проект для восстановления"),
    ("renders", "renders/*", "WAV по движкам, превью, покадровые CSV"),
    ("readme", "README.txt", "описание датасета и соглашений"),
]
DEFAULT_SELECTION = {key: True for key, _, _ in COMPONENTS}
NAME_BY_KEY = {key: name for key, name, _ in COMPONENTS}


def renders_dir(controller):
    return Path(controller.folder) / "exports" / "renders"


def exports_dir(controller):
    return Path(controller.folder) / "exports"


def render_files(controller):
    base = renders_dir(controller)
    out = []
    if not base.is_dir():
        return out
    for path in sorted(base.rglob("*")):
        if path.is_file() and path.suffix in (".wav", ".csv", ".json"):
            out.append(("renders/" + path.relative_to(base).as_posix(), path))
    return out


def rendered_scene_count(controller):
    base = renders_dir(controller)
    if not base.is_dir():
        return 0
    return len([p for p in base.rglob("*.wav") if not p.name.endswith("_mic1.wav")])


def readme_text(controller):
    project = controller.project
    stats = project.stats()
    lines = [
        "Датасет acustic",
        "Собран: {}".format(datetime.now().isoformat(timespec="seconds")),
        "Проект: {}".format(project.name),
        "",
        "Классов: {}".format(stats["classes"]),
        "Представителей: {}".format(stats["representatives"]),
        "Записей: {}".format(stats["recordings"]),
        "Разметки: {}".format(stats["markings"]),
        "Сцен в плане: {}".format(len((project.plan or {}).get("scenes", []))),
        "Готовых рендеров: {}".format(rendered_scene_count(controller)),
        "",
        "markings.csv                   — разметка записей",
        "representatives.csv            — классы-метки",
        "recordings.csv                 — список записей",
        "taxonomy.csv                   — группы проекта",
        "",
        "renders/<движок>/sc_XXXX.wav   — 4 канала, тетраэдр",
        "renders/<движок>/sc_XXXX.csv   — покадрово: t, class, representative,",
        "                                 active, azimuth, elevation, distance, x, y, z",
        "scenes.csv                     — строка на сцену и движок",
        "dataset.json                   — микрофоны, единицы, система координат",
        "",
        "Время в секундах от начала файла сцены. Углы в градусах.",
        "representative — индекс источника внутри сцены, с нуля.",
    ]
    return "\n".join(lines) + "\n"


def _disk_text(controller, name):
    path = exports_dir(controller) / name
    if path.is_file():
        return path.read_bytes()
    return None


def _string_components(controller, selection):
    project = controller.project
    out = {}
    if selection.get("taxonomy"):
        out["taxonomy.csv"] = csvio.csv_string(
            csvio.TAXONOMY_COLUMNS, csvio.taxonomy_rows(project)).encode("utf-8-sig")
    if selection.get("representatives"):
        out["representatives.csv"] = csvio.csv_string(
            csvio.REPRESENTATIVE_COLUMNS, csvio.representative_rows(project)).encode("utf-8-sig")
    if selection.get("recordings"):
        out["recordings.csv"] = csvio.csv_string(
            csvio.RECORDING_COLUMNS, csvio.recording_rows(project)).encode("utf-8-sig")
    if selection.get("markings"):
        out["markings.csv"] = csvio.csv_string(
            csvio.MARKING_COLUMNS, csvio.marking_rows(project)).encode("utf-8-sig")
    if selection.get("scenes"):
        blob = _disk_text(controller, "scenes.csv")
        if blob is None and (project.plan or {}).get("scenes"):
            blob = csvio.csv_string(csvio.SCENE_COLUMNS,
                                    csvio.scene_rows(project)).encode("utf-8-sig")
        if blob:
            out["scenes.csv"] = blob
    if selection.get("dataset"):
        blob = _disk_text(controller, "dataset.json")
        if blob:
            out["dataset.json"] = blob
    if selection.get("coverage") and project.coverage:
        out["coverage_report.json"] = json.dumps(
            project.coverage, ensure_ascii=False, indent=2).encode("utf-8")
    if selection.get("coverage_text") and project.coverage:
        from ..sampling.coverage import coverage_text
        out["coverage.txt"] = coverage_text(project.coverage).encode("utf-8")
    if selection.get("project"):
        out["project.json"] = json.dumps(project.to_dict(),
                                         ensure_ascii=False, indent=2).encode("utf-8")
    if selection.get("readme"):
        out["README.txt"] = readme_text(controller).encode("utf-8")
    return out


def _render_files(controller, selection):
    return render_files(controller) if selection.get("renders") else []


def component_sizes(controller, selection):
    strings = _string_components(controller, selection)
    render_total = sum(p.stat().st_size for _, p in _render_files(controller, selection))
    sizes = {}
    for key, _, _ in COMPONENTS:
        if key == "renders":
            sizes[key] = render_total
        else:
            blob = strings.get(NAME_BY_KEY[key])
            sizes[key] = len(blob) if blob else 0
    return sizes


def build_zip(controller, selection, target, on_progress=None):
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    strings = _string_components(controller, selection)
    renders = _render_files(controller, selection)
    total = len(strings) + len(renders)
    done = 0
    with zipfile.ZipFile(str(target), "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for name in sorted(strings):
            zf.writestr(name, strings[name])
            done += 1
            if on_progress:
                on_progress(done, total, name)
        for arcname, path in renders:
            zf.write(str(path), arcname)
            done += 1
            if on_progress:
                on_progress(done, total, arcname)
    return target

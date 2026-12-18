# -*- coding: utf-8 -*-
"""Сборка архива датасета. Единый источник содержимого ZIP.

Рендеры берутся с диска (exports/renders), а не из project.jobs: вкладка
«Синтез» пишет файлы напрямую, поэтому скан диска — единственный надёжный
источник. Вкладка «Экспорт» делегирует build_zip отсюда.
"""

import json
import zipfile
from datetime import datetime
from pathlib import Path

from . import csvio

COMPONENTS = [
    ("taxonomy", "taxonomy.csv", "иерархия классов"),
    ("representatives", "representatives.csv", "представители классов"),
    ("recordings", "recordings.csv", "WAV-записи"),
    ("markings", "markings.csv", "разметка: запись + представитель + интервал"),
    ("scenes", "scenes.csv", "план сцен с DOA и сплитом"),
    ("coverage", "coverage_report.json", "достигнутое покрытие выборки"),
    ("coverage_text", "coverage.txt", "отчёт о покрытии простыми словами"),
    ("project", "project.json", "полный проект для восстановления"),
    ("renders", "renders/*", "многоканальные WAV, превью, events.csv, manifest.json"),
    ("readme", "README.txt", "описание датасета и соглашений"),
]

DEFAULT_SELECTION = {key: True for key, _, _ in COMPONENTS}
NAME_BY_KEY = {key: name for key, name, _ in COMPONENTS}


def renders_dir(controller):
    return Path(controller.folder) / "exports" / "renders"


def render_files(controller):
    """Все файлы рендеров с диска: (имя в архиве, путь)."""
    renders = renders_dir(controller)
    out = []
    if not renders.is_dir():
        return out
    for path in sorted(renders.iterdir()):
        if path.is_file() and path.suffix in (".wav", ".csv", ".json"):
            out.append(("renders/" + path.name, path))
    return out


def rendered_scene_count(controller):
    renders = renders_dir(controller)
    if not renders.is_dir():
        return 0
    return len([p for p in renders.glob("*.wav") if not p.name.endswith("_mic1.wav")])


def readme_text(controller):
    project = controller.project
    stats = project.stats()
    coverage = project.coverage or {}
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
        "Модель: класс -> представитель -> разметка на записи.",
        "  recordings.csv       recording_id,file,duration_s,sample_rate,license,note",
        "  representatives.csv  representative_id,name,class_id,weight,gain_db,license,note",
        "  markings.csv         recording_id,representative_id,onset,offset,confidence,source",
        "  scenes.csv           representative_id,recording_id,onset,offset,azimuth,elevation,distance,split",
        "",
        "Время в секундах. Углы в градусах, DOA прямого пути относительно центра массива.",
        "Аудио: 4 канала (тетраэдр), 16 бит.",
    ]
    if coverage:
        splits = coverage.get("splits", {}) or {}
        rep_cell = coverage.get("representative_cell", {}) or {}
        lines += [
            "",
            "Покрытие выборки:",
            "  пар: {:.1f}%".format(coverage.get("pair_coverage", 0.0) * 100),
            "  представитель x ячейка: {:.1f}%".format(rep_cell.get("coverage", 0.0) * 100),
            "  отклонение класс x сектор: {:.2f}%".format(
                coverage.get("class_angle_deviation", 0.0) * 100),
            "  сплит train/val/test: {} / {} / {}".format(
                splits.get("train", 0), splits.get("val", 0), splits.get("test", 0)),
        ]
    return "\n".join(lines) + "\n"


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
    if selection.get("scenes") and (project.plan or {}).get("scenes"):
        out["scenes.csv"] = csvio.csv_string(
            csvio.SCENE_COLUMNS, csvio.scene_rows(project)).encode("utf-8-sig")
    if selection.get("coverage") and project.coverage:
        out["coverage_report.json"] = json.dumps(
            project.coverage, ensure_ascii=False, indent=2).encode("utf-8")
    if selection.get("coverage_text") and project.coverage:
        from ..sampling.coverage import coverage_text
        out["coverage.txt"] = coverage_text(project.coverage).encode("utf-8")
    if selection.get("project"):
        data = project.to_dict()
        data["jobs"] = [{k: v for k, v in j.items() if k != "log"} for j in data.get("jobs", [])]
        out["project.json"] = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    if selection.get("readme"):
        out["README.txt"] = readme_text(controller).encode("utf-8")
    return out


def _render_files(controller, selection):
    if not selection.get("renders"):
        return []
    return render_files(controller)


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

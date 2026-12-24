# -*- coding: utf-8 -*-
"""Сборка архива датасета. Рендеры берутся с диска: renders/<движок>/<часть>/."""

import json
import zipfile
from datetime import datetime
from pathlib import Path

from . import csvio

COMPONENTS = [
    ("taxonomy", "taxonomy.csv", "группы классов"),
    ("representatives", "representatives.csv", "классы (звуковые метки)"),
    ("recordings", "recordings.csv", "WAV-записи"),
    ("markings", "markings.csv", "разметка записей"),
    ("scenes", "scenes.csv", "сцены: комната, SNR, движок, файл"),
    ("dataset", "dataset.json", "микрофоны, единицы, формат колонок"),
    ("coverage", "coverage_report.json", "достигнутое покрытие выборки"),
    ("coverage_text", "coverage.txt", "отчёт о покрытии простыми словами"),
    ("project", "project.json", "полный проект для восстановления"),
    ("renders", "renders/*", "WAV и покадровые CSV по движкам и частям train/val/test"),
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
        if not path.is_file():
            continue
        if path.suffix == ".wav" and path.name.endswith("_mic1.wav"):
            continue  # старые превью-файлы не входят в датасет
        if path.suffix in (".wav", ".csv", ".json"):
            out.append(("renders/" + path.relative_to(base).as_posix(), path))
    return out


def rendered_scene_count(controller):
    base = renders_dir(controller)
    if not base.is_dir():
        return 0
    return len([p for p in base.rglob("*.wav")
                if not p.name.endswith("_mic1.wav")])


def readme_text(controller):
    project = controller.project
    stats = project.stats()
    lines = [
        "Датасет acustic",
        "Собран: {}".format(datetime.now().isoformat(timespec="seconds")),
        "Проект: {}".format(project.name),
        "",
        "Групп: {}".format(stats["classes"]),
        "Классов: {}".format(stats["representatives"]),
        "Записей: {}".format(stats["recordings"]),
        "Разметки: {}".format(stats["markings"]),
        "Сцен в плане: {}".format(len((project.plan or {}).get("scenes", []))),
        "Готовых рендеров: {}".format(rendered_scene_count(controller)),
        "",
        "markings.csv                   — разметка записей",
        "representatives.csv            — классы (звуковые метки)",
        "recordings.csv                 — список записей",
        "taxonomy.csv                   — плоские группы проекта",
        "",
        "renders/<движок>/<часть>/sc_XXXX.wav — многоканальный WAV (PCM 16 бит)",
        "renders/<движок>/<часть>/sc_XXXX.csv — покадрово только для звучащих",
        "                                       источников: t, class, representative,",
        "                                       snr_db, azimuth, elevation, distance, x, y, z",
        "Части: train (обучение), val (проверка), test (экзамен).",
        "Выходных файлов на сцену ровно два: .wav и .csv (превью _mic1 нет).",
        "scenes.csv                     — строка на сцену и движок",
        "dataset.json                   — микрофоны, единицы, система координат",
        "",
        "Время t в секундах от начала синтеза сцены (0). Углы в градусах.",
        "У каждого источника свой snr_db относительно фонового шума.",
        "representative — индекс источника внутри сцены, с нуля.",
        "Микрофонный массив размещён в случайной точке комнаты (mic_x/mic_y/mic_z).",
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
    if selection.get("scenes") or selection.get("dataset"):
        from ..synth import render
        rows, data = render.index_payload(controller)
        if selection.get("scenes"):
            out["scenes.csv"] = csvio.csv_string(
                render.SCENE_COLUMNS, rows).encode("utf-8-sig")
        if selection.get("dataset"):
            out["dataset.json"] = json.dumps(
                data, ensure_ascii=False, indent=2).encode("utf-8")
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
    tmp = target.with_name(target.name + ".tmp")
    strings = _string_components(controller, selection)
    renders = _render_files(controller, selection)
    total = len(strings) + len(renders)
    done = 0
    try:
        with zipfile.ZipFile(str(tmp), "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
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
        tmp.replace(target)
    except Exception:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        raise
    return target

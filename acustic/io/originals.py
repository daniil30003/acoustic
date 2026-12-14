# -*- coding: utf-8 -*-
"""
Снимки исходной разметки.

Копия берётся один раз, до того как приложение впервые перезапишет рабочий
sidecar рядом с WAV. Ключ — id записи, а не имя файла: два S-0001.csv из
разных наборов не должны затирать друг друга.
"""

import json
import shutil
from pathlib import Path

from ..model.schema import now_iso

DIR_NAME = ".acustic"
SUB_DIR = "originals"
INDEX_NAME = "index.json"


def service_dir(controller):
    path = Path(controller.folder) / DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def originals_dir(controller):
    path = service_dir(controller) / SUB_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


def _index_path(controller):
    return originals_dir(controller) / INDEX_NAME


def _load_index(controller):
    try:
        data = json.loads(_index_path(controller).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_index(controller, index):
    try:
        _index_path(controller).write_text(
            json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def ensure_snapshot(controller, recording, sidecar_path):
    """Вызывается перед первой записью рабочего sidecar. Ничего не перезаписывает."""
    if not controller.is_open:
        return "skip"
    index = _load_index(controller)
    if recording.id in index:
        return "exists"
    sidecar_path = Path(sidecar_path)
    entry = {"taken": now_iso(), "source": str(sidecar_path), "file": ""}
    if sidecar_path.is_file():
        try:
            target = originals_dir(controller) / (recording.id + ".csv")
            shutil.copy2(sidecar_path, target)
            entry["file"] = target.name
        except OSError:
            entry["file"] = ""
    index[recording.id] = entry
    _save_index(controller, index)
    return "taken" if entry["file"] else "absent"


def has_original(controller, recording):
    if not controller.is_open:
        return False
    entry = _load_index(controller).get(recording.id)
    return bool(entry and entry.get("file"))


def original_path(controller, recording):
    entry = _load_index(controller).get(recording.id) if controller.is_open else None
    if not entry or not entry.get("file"):
        return None
    return originals_dir(controller) / entry["file"]


def original_text(controller, recording):
    path = original_path(controller, recording)
    if path is None or not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return None


def taken_at(controller, recording):
    entry = _load_index(controller).get(recording.id) if controller.is_open else None
    return entry.get("taken", "") if entry else ""

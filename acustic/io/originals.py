# -*- coding: utf-8 -*-
"""
Снимки исходной разметки.

Копия берётся один раз, до импорта/изменения разметки. Ключ — id записи;
имя файла снапшота — безопасный хэш id (не выходит за пределы originals/).
Индекс пишется атомарно; отсутствующий источник не кэшируется как «снятый».
"""

import hashlib
import json
import re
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
        data = json.loads(_index_path(controller).read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_index(controller, index):
    try:
        target = _index_path(controller)
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(target)
    except OSError:
        pass


def _snapshot_name(recording_id):
    digest = hashlib.sha1(str(recording_id).encode("utf-8")).hexdigest()[:16]
    return "orig_" + digest + ".csv"


def _inside_annotations(controller, path):
    try:
        return Path(path).resolve().is_relative_to((Path(controller.folder) / "annotations").resolve())
    except (AttributeError, OSError, ValueError):
        return False


def ensure_snapshot(controller, recording, sidecar_path):
    """Снимает исходный CSV до первого импорта. Ничего не перезаписывает."""
    if not controller.is_open:
        return "skip"
    index = _load_index(controller)
    sidecar_path = Path(sidecar_path) if sidecar_path else None
    if sidecar_path is not None and _inside_annotations(controller, sidecar_path):
        return "skip"
    entry = index.get(recording.id)
    if entry and entry.get("file") and (originals_dir(controller) / entry["file"]).is_file():
        return "exists"
    if sidecar_path is None or not sidecar_path.is_file():
        # отсутствие источника не кэшируем: позже файл может появиться
        return "absent"
    target = originals_dir(controller) / _snapshot_name(recording.id)
    try:
        shutil.copy2(sidecar_path, target)
    except OSError:
        return "absent"
    entry = {"taken": now_iso(), "source": str(sidecar_path), "file": target.name}
    index[recording.id] = entry
    _save_index(controller, index)
    return "taken"


def has_original(controller, recording):
    if not controller.is_open or recording is None:
        return False
    entry = _load_index(controller).get(recording.id)
    if not entry or not entry.get("file"):
        return False
    try:
        return (originals_dir(controller) / entry["file"]).is_file()
    except OSError:
        return False


def original_path(controller, recording):
    entry = _load_index(controller).get(recording.id) if controller.is_open else None
    if not entry or not entry.get("file"):
        return None
    return originals_dir(controller) / entry["file"]


def original_text(controller, recording):
    from . import csvio
    path = original_path(controller, recording)
    if path is None or not path.is_file():
        return None
    try:
        return csvio.read_text(path)
    except (OSError, csvio.CsvError):
        return None


def taken_at(controller, recording):
    entry = _load_index(controller).get(recording.id) if controller.is_open else None
    return entry.get("taken", "") if entry else ""

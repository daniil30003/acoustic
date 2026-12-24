# -*- coding: utf-8 -*-
"""
Хранилище проекта: обычный JSON-файл в папке проекта.

Запись атомарная: сначала временный файл, затем замена. Предыдущая версия
сохраняется в backups/, чтобы повреждение не уничтожало работу.
"""

import json
import shutil
from datetime import datetime
from pathlib import Path

from .schema import Project

PROJECT_FILE = "project.json"
ASSETS_DIR = "assets"
EXPORTS_DIR = "exports"
BACKUPS_DIR = "backups"
MAX_BACKUPS = 5


class StoreError(Exception):
    pass


def is_project_folder(path):
    return (Path(path) / PROJECT_FILE).is_file()


def init_folder(path, exist_ok=True):
    path = Path(path)
    if path.exists() and not path.is_dir():
        raise StoreError("Путь занят файлом: " + str(path))
    path.mkdir(parents=True, exist_ok=True)
    for name in (ASSETS_DIR, EXPORTS_DIR, BACKUPS_DIR):
        (path / name).mkdir(exist_ok=True)
    return path


def save(folder, project):
    folder = Path(folder)
    init_folder(folder)
    target = folder / PROJECT_FILE
    tmp = folder / (PROJECT_FILE + ".tmp")

    data = project.to_dict()
    text = json.dumps(data, ensure_ascii=False, indent=2)
    tmp.write_text(text, encoding="utf-8")

    if target.exists():
        _backup(folder, target)
    tmp.replace(target)
    return target


def load(folder):
    folder = Path(folder)
    target = folder / PROJECT_FILE
    if not target.is_file():
        raise StoreError("В папке нет " + PROJECT_FILE + ": " + str(folder))
    try:
        data = json.loads(target.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise StoreError("Файл проекта повреждён: ожидался JSON-объект")
        return Project.from_dict(data)
    except StoreError:
        raise
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError,
            AttributeError, KeyError) as exc:
        raise StoreError("Файл проекта повреждён: {}".format(exc)) from exc


def _backup(folder, target):
    backups = folder / BACKUPS_DIR
    backups.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    candidate = backups / ("project_" + stamp + ".json")
    index = 2
    while candidate.exists():
        candidate = backups / ("project_{}_{}.json".format(stamp, index))
        index += 1
    shutil.copy2(target, candidate)
    items = sorted(backups.glob("project_*.json"), key=lambda p: (p.stat().st_mtime, p.name))
    for old in items[:-MAX_BACKUPS]:
        try:
            old.unlink()
        except OSError:
            pass

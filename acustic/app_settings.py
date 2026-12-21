# -*- coding: utf-8 -*-
"""Настройки приложения: хранятся вне проекта, в профиле пользователя."""

import json
import os
import sys
from pathlib import Path

APP_DIR_NAME = "acustic"
FILE_NAME = "settings.json"
RECENT_LIMIT = 8

DEFAULTS = {
    "last_project": "",
    "recent_projects": [],
    "last_dir": "",
    "geometry": "",
    "window_state": "",
    "last_tab": 0,
    "volume": 0.8,
    "muted": False,
    "theme": "light",
}


def settings_dir():
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = str(Path.home() / "Library" / "Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / APP_DIR_NAME


def settings_path():
    return settings_dir() / FILE_NAME


def load():
    try:
        data = json.loads(settings_path().read_text(encoding="utf-8"))
    except Exception:
        data = {}
    result = dict(DEFAULTS)
    for key in DEFAULTS:
        if key in data:
            result[key] = data[key]
    if not isinstance(result["recent_projects"], list):
        result["recent_projects"] = []
    result["recent_projects"] = _migrate_recent(result["recent_projects"])
    if result.get("theme") not in ("light", "dark"):
        result["theme"] = "light"
    return result


def save(data):
    try:
        folder = settings_dir()
        folder.mkdir(parents=True, exist_ok=True)
        target = settings_path()
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(target)
        return True
    except Exception:
        return False


def push_recent(settings, folder):
    """Добавляет проект в recent_projects как {name, path}; дедуп по пути."""
    folder = str(folder)
    entry = {"name": Path(folder).name, "path": folder}
    recent = []
    for p in settings.get("recent_projects", []):
        if recent_path(p) != folder:
            recent.append(p)
    recent.insert(0, entry)
    settings["recent_projects"] = recent[:RECENT_LIMIT]
    settings["last_project"] = folder
    settings["last_dir"] = str(Path(folder).parent)
    return settings


def _migrate_recent(entries):
    """Старый формат [str] -> новый [dict {name, path}]. Идемпотентно."""
    out = []
    for p in (entries or []):
        if isinstance(p, dict) and p.get("path"):
            out.append(p)
        elif isinstance(p, str) and p:
            out.append({"name": Path(p).name, "path": p})
    return out


def recent_name(entry):
    """Отображаемое имя недавнего проекта (без пути).

    Принимает оба формата:
      * строка-путь (старый) -> Path(entry).name
      * dict {"name": ..., "path": ...} (новый, см. fix37)
    """
    if isinstance(entry, dict):
        return (entry.get("name")
                or Path(entry.get("path", "")).name
                or str(entry.get("path", "")))
    return Path(str(entry)).name or str(entry)


def recent_path(entry):
    """Путь к файлу проекта для открытия. Принимает оба формата."""
    if isinstance(entry, dict):
        return entry.get("path", "")
    return str(entry)

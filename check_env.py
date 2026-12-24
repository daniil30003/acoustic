#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Проверка окружения перед запуском."""

import importlib
import platform
import sys


def probe(name):
    try:
        mod = importlib.import_module(name)
    except Exception as exc:
        return None, str(exc)
    return getattr(mod, "__version__", "установлен"), None


def main():
    print("Python      :", sys.version.split()[0])
    print("Платформа   :", platform.platform())
    print()

    qt_ok = False
    for name in ("PySide6", "PySide2"):
        ver, err = probe(name)
        if ver:
            print("Qt бэкенд   :", name, ver)
            qt_ok = True
            break
        print("Qt бэкенд   :", name, "нет —", err)

    missing = []
    for name in ("numpy", "pyqtgraph"):
        ver, err = probe(name)
        print("{:<12}: {}".format(name, ver if ver else "нет — " + str(err)))
        if not ver:
            missing.append(name)

    print()
    print("Аудио-бэкенды:")
    try:
        from acustic.audio.player import probe_backends
        for name, ok, reason in probe_backends():
            print("  {:<14}: {}".format(name, "да" if ok else ("нет — " + reason)))
    except Exception as exc:
        print("  не удалось проверить:", exc)

    print()
    if not qt_ok or missing:
        if not qt_ok:
            print("Qt не найден.", end=" ")
        if missing:
            print("Не хватает пакетов: {}.".format(", ".join(missing)), end=" ")
        print("Выполните: pip install -r requirements.txt")
        return 1
    print("Окружение пригодно для запуска.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

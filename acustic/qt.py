# -*- coding: utf-8 -*-
"""Единая точка импорта Qt: PySide6 или PySide2."""

BACKEND = None

try:
    from PySide6 import QtCore, QtGui, QtWidgets
    from PySide6.QtCore import Qt, Signal, Slot, QSize, QTimer
    from PySide6.QtGui import QAction, QShortcut
    BACKEND = "PySide6"
except ImportError as exc6:
    try:
        from PySide2 import QtCore, QtGui, QtWidgets
        from PySide2.QtCore import Qt, Signal, Slot, QSize, QTimer
        from PySide2.QtWidgets import QAction, QShortcut
        BACKEND = "PySide2"
    except ImportError as exc2:
        raise ImportError(
            "Не найден Qt. Установите PySide6 или PySide2.\n"
            "PySide6: {}\nPySide2: {}".format(exc6, exc2)
        ) from exc2


def exec_app(app):
    return app.exec() if hasattr(app, "exec") else app.exec_()


def exec_dialog(dlg):
    return dlg.exec() if hasattr(dlg, "exec") else dlg.exec_()


def enable_high_dpi():
    if BACKEND != "PySide6":
        for name in ("AA_EnableHighDpiScaling", "AA_UseHighDpiPixmaps"):
            attr = getattr(Qt, name, None)
            if attr is not None:
                QtCore.QCoreApplication.setAttribute(attr, True)


def event_pos(event):
    if hasattr(event, "position"):
        return event.position().toPoint()
    return event.pos()


__all__ = [
    "QtCore", "QtGui", "QtWidgets", "Qt", "Signal", "Slot", "QSize", "QTimer",
    "QAction", "QShortcut", "BACKEND", "exec_app", "exec_dialog",
    "enable_high_dpi", "event_pos",
]

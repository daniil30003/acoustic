# -*- coding: utf-8 -*-
"""
Применение темы.

Fusion + один QSS из токенов: одинаково выглядит на Windows, Astra и macOS,
потому что не опирается на нативный стиль системы.
"""

from ..qt import QtCore, QtGui, QtWidgets
from . import palette

C = palette.tokens("light")
_NAME = "light"


class _Notifier(QtCore.QObject):
    changed = QtCore.Signal(str)


NOTIFIER = _Notifier()


def name():
    return _NAME


def is_dark():
    return bool(C["is_dark"])


def class_color(class_id):
    return palette.class_color(class_id, _NAME)


def on_color(hex_color):
    return palette.on_color(hex_color)


def color(key):
    return QtGui.QColor(C[key])


def _qt_palette(t):
    pal = QtGui.QPalette()
    roles = {
        QtGui.QPalette.Window: t["bg"],
        QtGui.QPalette.WindowText: t["text"],
        QtGui.QPalette.Base: t["surface"],
        QtGui.QPalette.AlternateBase: t["surface_alt"],
        QtGui.QPalette.Text: t["text"],
        QtGui.QPalette.Button: t["surface_alt"],
        QtGui.QPalette.ButtonText: t["text"],
        QtGui.QPalette.ToolTipBase: t["overlay"],
        QtGui.QPalette.ToolTipText: t["text"],
        QtGui.QPalette.Highlight: t["accent"],
        QtGui.QPalette.HighlightedText: t["accent_text"],
        QtGui.QPalette.Link: t["accent"],
    }
    for role, value in roles.items():
        pal.setColor(role, QtGui.QColor(value))
    if hasattr(QtGui.QPalette, "PlaceholderText"):
        pal.setColor(QtGui.QPalette.PlaceholderText, QtGui.QColor(t["faint"]))
    for role in (QtGui.QPalette.Text, QtGui.QPalette.ButtonText, QtGui.QPalette.WindowText):
        pal.setColor(QtGui.QPalette.Disabled, role, QtGui.QColor(t["faint"]))
    return pal


def _apply_pyqtgraph():
    try:
        import pyqtgraph as pg
    except Exception:
        return
    try:
        pg.setConfigOptions(antialias=False, background=C["plot_bg"], foreground=C["plot_fg"])
    except Exception:
        pass


def apply(app, theme_name):
    global _NAME
    _NAME = "dark" if theme_name == "dark" else "light"
    C.clear()
    C.update(palette.tokens(_NAME))
    if app is not None:
        try:
            app.setStyle("Fusion")
        except Exception:
            pass
        app.setPalette(_qt_palette(C))
        app.setStyleSheet(palette.qss(_NAME))
    _apply_pyqtgraph()
    NOTIFIER.changed.emit(_NAME)
    return _NAME


def toggle(app):
    return apply(app, "light" if _NAME == "dark" else "dark")

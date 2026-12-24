# -*- coding: utf-8 -*-
"""Создание приложения и главного окна."""

import sys

from . import APP_NAME, __version__, app_settings
from .qt import QtWidgets, enable_high_dpi, exec_app, BACKEND
from .model.project import ProjectController
from .ui import theme
from .ui.main_window import MainWindow


_TRANSLATORS = []


def _install_ru_translators(app):
    """Русские стандартные кнопки Qt: Да, Нет, ОК, Отмена."""
    from pathlib import Path as _Path
    from .qt import QtCore
    dirs = []
    try:
        dirs.append(QtCore.QLibraryInfo.path(QtCore.QLibraryInfo.TranslationsPath))
    except Exception:
        try:
            dirs.append(QtCore.QLibraryInfo.location(QtCore.QLibraryInfo.TranslationsPath))
        except Exception:
            pass
    try:
        dirs.append(str(_Path(QtCore.__file__).resolve().parent / "translations"))
    except Exception:
        pass
    for name in ("qtbase_ru", "qt_ru"):
        for directory in dirs:
            if not directory:
                continue
            translator = QtCore.QTranslator(app)
            if translator.load(name + ".qm", directory):
                app.installTranslator(translator)
                _TRANSLATORS.append(translator)
                break


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    enable_high_dpi()
    app = QtWidgets.QApplication(argv)
    _install_ru_translators(app)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(APP_NAME)

    settings = app_settings.load()
    theme.apply(app, settings.get("theme", "light"))

    controller = ProjectController()
    window = MainWindow(controller, settings)
    if not controller.is_open:
        if not window.startup_choose_project():
            window.deleteLater()
            return 0
    window.show()
    window.statusBar().showMessage("Запуск. Qt: " + str(BACKEND), 5000)

    code = exec_app(app)
    app_settings.save(window.collect_settings())
    return code

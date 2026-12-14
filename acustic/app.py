# -*- coding: utf-8 -*-
"""Создание приложения и главного окна."""

import sys

from . import APP_NAME, __version__, app_settings
from .qt import QtWidgets, enable_high_dpi, exec_app, BACKEND
from .model.project import ProjectController
from .ui import theme
from .ui.main_window import MainWindow


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    enable_high_dpi()
    app = QtWidgets.QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(APP_NAME)

    settings = app_settings.load()
    theme.apply(app, settings.get("theme", "light"))

    controller = ProjectController()
    window = MainWindow(controller, settings)
    window.show()
    window.statusBar().showMessage("Готово. Qt: " + str(BACKEND), 5000)

    code = exec_app(app)
    app_settings.save(window.collect_settings())
    return code

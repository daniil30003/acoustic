# -*- coding: utf-8 -*-
"""Создание приложения и главного окна."""

import sys

from . import APP_NAME, __version__
from .qt import QtWidgets, enable_high_dpi, exec_app, BACKEND
from .model.project import ProjectController
from .ui.main_window import MainWindow


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    enable_high_dpi()
    app = QtWidgets.QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(APP_NAME)

    controller = ProjectController()
    window = MainWindow(controller)
    window.resize(1180, 760)
    window.show()
    window.statusBar().showMessage("Готово. Бэкенд Qt: " + str(BACKEND), 6000)
    return exec_app(app)

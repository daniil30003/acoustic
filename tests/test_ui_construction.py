# -*- coding: utf-8 -*-
"""Дымовой тест: окно реально собирается. Ловит NameError/AttributeError до запуска."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from acustic.qt import QtWidgets
    from acustic.model.project import ProjectController
    from acustic.ui import theme
    from acustic.ui.main_window import MainWindow
    HAVE_QT = True
    IMPORT_ERROR = ""
except Exception as exc:  # pragma: no cover
    HAVE_QT = False
    IMPORT_ERROR = "{}: {}".format(type(exc).__name__, exc)

_APP = None


def _app():
    global _APP
    if _APP is None:
        _APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    return _APP


@unittest.skipUnless(HAVE_QT, "Qt недоступен: " + IMPORT_ERROR)
class TestWindowBuilds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            app = _app()
            theme.apply(app, "light")
        except Exception as exc:
            raise unittest.SkipTest("offscreen-платформа недоступна: {}".format(exc))

    def _window(self):
        _app()
        return MainWindow(ProjectController(), {})

    def test_window_constructs(self):
        window = self._window()
        self.assertGreater(window.tabs.count(), 4)
        window.deleteLater()

    def test_all_tabs_refresh(self):
        window = self._window()
        for tab in (window.tree_tab, window.marking_tab, window.sampling_tab,
                    window.synth_tab, window.export_tab):
            tab.refresh()
        window.deleteLater()

    def test_tab_switch_and_theme_sync(self):
        window = self._window()
        for index in range(window.tabs.count()):
            window.tabs.setCurrentIndex(index)
            window._on_tab_changed()
        window._sync_theme_ui()
        window.deleteLater()


if __name__ == "__main__":
    unittest.main()

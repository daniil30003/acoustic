# -*- coding: utf-8 -*-
"""Главное окно: меню, вкладки, тема, звук, память приложения."""

from pathlib import Path

from ..qt import QtWidgets, QtGui, Qt, QtCore, QAction
from ..io.csvio import CsvError
from ..io import sidecar
from ..audio.player import AudioPlayer
from .. import app_settings
from . import theme
from .dialogs import ReportDialog
from .tree import TreeTab
from .marking import MarkingTab
from .sampling import SamplingTab
from .synth import SynthesisTab
from .export import ExportTab

CSV_KINDS = ["taxonomy", "representatives", "recordings", "markings"]


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, controller, settings=None):
        super().__init__()
        self.controller = controller
        self.settings = dict(app_settings.DEFAULTS if settings is None else settings)
        self.setWindowTitle("acustic")
        self.player = AudioPlayer(self)
        self.player.set_volume(float(self.settings.get("volume", 0.8)))
        self.player.set_muted(bool(self.settings.get("muted", False)))

        self._build_tabs()
        self._build_actions()
        self._build_menu()
        self._build_statusbar()
        self._restore_window()
        self._refresh()
        self._open_last_project()
        theme.NOTIFIER.changed.connect(lambda *_: self._sync_theme_ui())

    # ---------- построение ----------

    def _build_tabs(self):
        self.tabs = QtWidgets.QTabWidget()
        self.info = QtWidgets.QPlainTextEdit()
        self.info.setReadOnly(True)
        self.info.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.tabs.addTab(self.info, "Сводка")

        self.tree_tab = TreeTab(self.controller, self._refresh)
        self.marking_tab = MarkingTab(self.controller, self.player, self._refresh)
        self.sampling_tab = SamplingTab(self.controller, self._refresh)
        self.synth_tab = SynthesisTab(self.controller, self._refresh)
        self.export_tab = ExportTab(self.controller, self._refresh)

        self.tabs.addTab(self.tree_tab, "Классы и представители")
        self.tabs.addTab(self.marking_tab, "Записи и разметка")
        self.tabs.addTab(self.sampling_tab, "Выборка")
        self.tabs.addTab(self.synth_tab, "Синтез")
        self.tabs.addTab(self.export_tab, "Экспорт")
        self.tabs.addTab(self.info, "Сводка")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.setCentralWidget(self.tabs)

    def _build_actions(self):
        self.act_new = QAction("Создать проект…", self)
        self.act_new.setShortcut(QtGui.QKeySequence.New)
        self.act_new.triggered.connect(self.on_new)
        self.act_open = QAction("Открыть проект…", self)
        self.act_open.setShortcut(QtGui.QKeySequence.Open)
        self.act_open.triggered.connect(self.on_open)
        self.act_save = QAction("Сохранить", self)
        self.act_save.setShortcut(QtGui.QKeySequence.Save)
        self.act_save.triggered.connect(self.on_save)
        self.act_close = QAction("Закрыть проект", self)
        self.act_close.triggered.connect(self.on_close_project)
        self.act_quit = QAction("Выход", self)
        self.act_quit.setShortcut(QtGui.QKeySequence.Quit)
        self.act_quit.triggered.connect(self.close)

        self.act_undo = QAction("Отменить", self)
        self.act_undo.setShortcut(QtGui.QKeySequence.Undo)
        self.act_undo.setShortcutContext(Qt.WindowShortcut)
        self.act_undo.triggered.connect(self.on_undo)

        self.act_redo = QAction("Повторить", self)
        self.act_redo.setShortcuts([QtGui.QKeySequence.Redo,
                                    QtGui.QKeySequence("Ctrl+Y"),
                                    QtGui.QKeySequence("Ctrl+Shift+Z")])
        self.act_redo.setShortcutContext(Qt.WindowShortcut)
        self.act_redo.triggered.connect(self.on_redo)

        self.act_export = QAction("Перейти к экспорту", self)
        self.act_export.triggered.connect(self.on_export)
        self.act_env = QAction("Окружение", self)
        self.act_env.triggered.connect(self.on_env)
        self.act_about = QAction("О программе", self)
        self.act_about.triggered.connect(self.on_about)
        self.act_settings_path = QAction("Где хранятся настройки", self)
        self.act_settings_path.triggered.connect(self.on_settings_path)

        self.act_theme_light = QAction("Светлая", self)
        self.act_theme_light.setCheckable(True)
        self.act_theme_light.triggered.connect(lambda: self.set_theme("light"))
        self.act_theme_dark = QAction("Тёмная", self)
        self.act_theme_dark.setCheckable(True)
        self.act_theme_dark.triggered.connect(lambda: self.set_theme("dark"))
        self.act_theme_toggle = QAction("Переключить тему", self)
        self.act_theme_toggle.setShortcut(QtGui.QKeySequence("Ctrl+Shift+T"))
        self.act_theme_toggle.setShortcutContext(Qt.WindowShortcut)
        self.act_theme_toggle.triggered.connect(self.toggle_theme)

        self.csv_actions = {}
        for kind in CSV_KINDS:
            action = QAction("Импорт {}.csv…".format(kind), self)
            action.triggered.connect(lambda checked=False, k=kind: self.on_import(k))
            self.csv_actions[kind] = action

    def _build_menu(self):
        menu = self.menuBar()
        self.menu_project = menu.addMenu("Проект")
        self.menu_project.addAction(self.act_new)
        self.menu_project.addAction(self.act_open)
        self.menu_recent = self.menu_project.addMenu("Недавние проекты")
        self.menu_project.addSeparator()
        self.menu_project.addAction(self.act_save)
        self.menu_project.addAction(self.act_close)
        self.menu_project.addSeparator()
        self.menu_project.addAction(self.act_quit)
        self.menu_project.aboutToShow.connect(self._rebuild_recent)

        m_edit = menu.addMenu("Правка")
        m_edit.addAction(self.act_undo)
        m_edit.addAction(self.act_redo)

        m_view = menu.addMenu("Вид")
        group = QtGui.QActionGroup(self)
        group.setExclusive(True)
        for action in (self.act_theme_light, self.act_theme_dark):
            group.addAction(action)
            m_view.addAction(action)
        m_view.addSeparator()
        m_view.addAction(self.act_theme_toggle)

        m_csv = menu.addMenu("CSV")
        for kind in CSV_KINDS:
            m_csv.addAction(self.csv_actions[kind])
        m_csv.addSeparator()
        m_csv.addAction(self.act_export)

        m_help = menu.addMenu("Справка")
        m_help.addAction(self.act_env)
        m_help.addAction(self.act_settings_path)
        m_help.addAction(self.act_about)

    def _build_statusbar(self):
        bar = self.statusBar()

        self.theme_button = QtWidgets.QToolButton()
        self.theme_button.setCheckable(True)
        self.theme_button.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.theme_button.clicked.connect(self.toggle_theme)
        bar.addPermanentWidget(self.theme_button)

        self.sound_button = QtWidgets.QToolButton()
        self.sound_button.setCheckable(True)
        self.sound_button.setChecked(bool(self.settings.get("muted", False)))
        self.sound_button.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.sound_button.toggled.connect(self._on_mute_toggled)
        bar.addPermanentWidget(self.sound_button)

        self.volume_slider = QtWidgets.QSlider(Qt.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(int(float(self.settings.get("volume", 0.8)) * 100))
        self.volume_slider.setFixedWidth(110)
        self.volume_slider.valueChanged.connect(self._on_volume_changed)
        bar.addPermanentWidget(self.volume_slider)

        if not self.player.available:
            self.sound_button.setEnabled(False)
            self.volume_slider.setEnabled(False)
            self.sound_button.setText("Звук недоступен")
            self.sound_button.setToolTip(self.player.error_text or "нет аудио-бэкенда")
        elif not self.player.supports_volume:
            self.volume_slider.setEnabled(False)
            self.volume_slider.setToolTip(
                "Бэкенд {} не управляет громкостью".format(self.player.backend_name))
        self._sync_theme_ui()

    def _sync_theme_ui(self):
        dark = theme.name() == "dark"
        self.act_theme_light.setChecked(not dark)
        self.act_theme_dark.setChecked(dark)
        self.theme_button.setChecked(dark)
        self.theme_button.setText("Тёмная" if dark else "Светлая")
        self.theme_button.setToolTip("Переключить тему (Ctrl+Shift+T)")
        if not self.player.available:
            self.sound_button.setText("Звук недоступен")
        else:
            self.sound_button.setText("Звук выключен" if self.sound_button.isChecked()
                                      else "Звук включён")

    def set_theme(self, name):
        theme.apply(QtWidgets.QApplication.instance(), name)
        self.settings["theme"] = theme.name()
        self.save_settings()
        self._refresh()
        self.statusBar().showMessage(
            "Тема: " + ("тёмная" if theme.name() == "dark" else "светлая"), 3000)

    def toggle_theme(self):
        self.set_theme("light" if theme.name() == "dark" else "dark")

    def _restore_window(self):
        geometry = self.settings.get("geometry") or ""
        state = self.settings.get("window_state") or ""
        restored = False
        if geometry:
            try:
                restored = bool(self.restoreGeometry(
                    QtCore.QByteArray.fromBase64(geometry.encode("ascii"))))
            except Exception:
                restored = False
        if not restored:
            self.resize(1240, 820)
        if state:
            try:
                self.restoreState(QtCore.QByteArray.fromBase64(state.encode("ascii")))
            except Exception:
                pass
        index = int(self.settings.get("last_tab", 1))
        if 0 <= index < self.tabs.count():
            self.tabs.setCurrentIndex(index)

    def _open_last_project(self):
        folder = self.settings.get("last_project") or ""
        if not folder or not Path(folder).is_dir():
            return
        try:
            self.controller.open(folder)
            sidecar.load_missing(self.controller)
        except Exception as exc:
            self.statusBar().showMessage("Не удалось открыть прошлый проект: {}".format(exc), 10000)
            self.settings["last_project"] = ""
            return
        self._refresh()
        self.statusBar().showMessage("Открыт прошлый проект: " + folder, 6000)

    def _rebuild_recent(self):
        self.menu_recent.clear()
        recent = self.settings.get("recent_projects") or []
        if not recent:
            action = self.menu_recent.addAction("(пусто)")
            action.setEnabled(False)
            return
        for folder in recent:
            action = self.menu_recent.addAction(Path(folder).name + "  —  " + folder)
            action.setEnabled(Path(folder).is_dir())
            action.triggered.connect(lambda checked=False, f=folder: self.open_folder(f))

    # ---------- настройки ----------

    def collect_settings(self):
        data = dict(self.settings)
        try:
            data["geometry"] = bytes(self.saveGeometry().toBase64()).decode("ascii")
            data["window_state"] = bytes(self.saveState().toBase64()).decode("ascii")
        except Exception:
            pass
        data["last_tab"] = self.tabs.currentIndex()
        data["volume"] = self.player.volume()
        data["muted"] = self.player.muted()
        data["theme"] = theme.name()
        if self.controller.is_open:
            data["last_project"] = str(self.controller.folder)
        return data

    def save_settings(self):
        self.settings = self.collect_settings()
        app_settings.save(self.settings)

    def _start_dir(self):
        for key in ("last_dir", "last_project"):
            value = self.settings.get(key) or ""
            if value and Path(value).is_dir():
                return value
        return str(Path.home())

    # ---------- состояние ----------

    def _refresh(self):
        opened = self.controller.is_open
        for act in [self.act_save, self.act_close, self.act_export] + list(self.csv_actions.values()):
            act.setEnabled(opened)
        self.act_undo.setEnabled(self.controller.can_undo)
        self.act_redo.setEnabled(self.controller.can_redo)
        self.act_undo.setToolTip(self.controller.undo_label() or "Отменить")
        self.act_redo.setToolTip(self.controller.redo_label() or "Повторить")
        self.setWindowTitle(self.controller.title())

        lines = []
        if not opened:
            lines.append("Проект не открыт.")
            lines.append("")
            lines.append("Создайте проект: меню Проект → Создать проект…")
            lines.append("или откройте существующий: Проект → Открыть проект…")
            lines.append("")
            lines.append("Последний проект открывается автоматически при запуске.")
            lines.append("Настройки приложения: " + str(app_settings.settings_path()))
        else:
            s = self.controller.stats()
            plan = self.controller.project.plan or {}
            done = len([j for j in self.controller.project.jobs if j.get("status") == "done"])
            lines.append("Проект      : " + self.controller.project.name)
            lines.append("Папка       : " + str(self.controller.folder))
            lines.append("")
            lines.append("Классов          : {}".format(s["classes"]))
            lines.append("Наборов          : {}".format(s.get("collections", 0)))
            lines.append("Представителей   : {}".format(s["representatives"]))
            lines.append("Записей          : {}".format(s["recordings"]))
            lines.append("Отметок разметки : {}".format(s["markings"]))
            lines.append("Меток без класса : {}".format(s.get("unresolved", 0)))
            lines.append("Сцен в плане     : {}".format(len(plan.get("scenes", []))))
            lines.append("Готовых рендеров : {}".format(done))
            lines.append("")
            lines.append("Тема: " + ("тёмная" if theme.name() == "dark" else "светлая"))
        self.info.setPlainText("\n".join(lines))

        for tab in (self.tree_tab, self.marking_tab, self.sampling_tab,
                    self.synth_tab, self.export_tab):
            try:
                tab.refresh()
            except Exception as exc:
                self.statusBar().showMessage(
                    "Ошибка обновления {}: {}".format(type(tab).__name__, exc), 8000)
        try:
            sidecar.sync_all(self.controller)
        except Exception:
            pass

    def _on_tab_changed(self, *_):
        if self.tabs.currentWidget() is not self.marking_tab:
            self.player.stop()

    def _on_mute_toggled(self, checked):
        self.player.set_muted(checked)
        self.sound_button.setText("Звук выключен" if checked else "Звук включён")

    def _on_volume_changed(self, value):
        self.player.set_volume(value / 100.0)

    # ---------- проекты ----------

    def open_folder(self, folder):
        try:
            self.controller.open(folder)
            sidecar.load_missing(self.controller)
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка", str(exc))
            return
        app_settings.push_recent(self.settings, folder)
        self.save_settings()
        self._refresh()
        self.statusBar().showMessage("Проект открыт: " + str(folder), 6000)

    def on_new(self):
        folder = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Папка для нового проекта", self._start_dir())
        if not folder:
            return
        name, ok = QtWidgets.QInputDialog.getText(self, "Название проекта", "Название:",
                                                  text=Path(folder).name)
        if not ok:
            return
        demo = QtWidgets.QMessageBox.question(
            self, "Наполнение", "Добавить демонстрационные классы и представителей?",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No) == QtWidgets.QMessageBox.Yes
        try:
            self.controller.create(folder, name=name, demo=demo)
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка", str(exc))
            return
        app_settings.push_recent(self.settings, folder)
        self.save_settings()
        self._refresh()

    def on_open(self):
        folder = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Папка проекта", self._start_dir())
        if folder:
            self.open_folder(folder)

    def on_save(self):
        try:
            self.controller.save()
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка сохранения", str(exc))
            return
        self.save_settings()
        self._refresh()
        self.statusBar().showMessage("Сохранено", 4000)

    def on_close_project(self):
        self.player.stop()
        self.controller.close()
        self.settings["last_project"] = ""
        self.save_settings()
        self._refresh()

    def on_undo(self):
        if self.controller.undo():
            self._refresh()
            self.statusBar().showMessage("Отменено", 3000)

    def on_redo(self):
        if self.controller.redo():
            self._refresh()
            self.statusBar().showMessage("Повторено", 3000)

    def on_import(self, kind):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Выберите {}.csv".format(kind), self._start_dir(), "CSV (*.csv);;Все файлы (*)")
        if not path:
            return
        try:
            report = self.controller.check_csv(kind, path)
        except CsvError as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка чтения", str(exc))
            return
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка", str(exc))
            return
        if ReportDialog.show_report("Проверка {}.csv".format(kind), report, self, allow_apply=True):
            self.controller.apply_csv(kind, report)
            self._refresh()

    def on_export(self):
        self.tabs.setCurrentWidget(self.export_tab)

    def on_env(self):
        import platform
        import sys
        from ..qt import BACKEND
        from .waveform import HAVE_PYQTGRAPH
        from ..synth import registry
        text = ("Python: {}\nПлатформа: {}\nQt бэкенд: {}\nТема: {}\nВолна: {}\nЗвук: {}\n\nДвижки:\n{}").format(
            sys.version.split()[0], platform.platform(), BACKEND, theme.name(),
            "да" if HAVE_PYQTGRAPH else "нет",
            self.player.backend_name if self.player.available else "нет",
            "\n".join("  " + e.describe() for e in registry.engines()))
        QtWidgets.QMessageBox.information(self, "Окружение", text)

    def on_settings_path(self):
        QtWidgets.QMessageBox.information(
            self, "Настройки приложения",
            "Файл настроек:\n{}\n\nЗдесь хранятся последний проект, недавние, геометрия окна, "
            "тема и параметры звука.".format(app_settings.settings_path()))

    def on_about(self):
        QtWidgets.QMessageBox.about(
            self, "О программе",
            "acustic\n\nКласс → представитель → разметка на записи → выборка → синтез → экспорт.")

    def closeEvent(self, event):
        try:
            if self.synth_tab.worker is not None and self.synth_tab.worker.isRunning():
                self.synth_tab.worker.request_cancel()
                self.synth_tab.worker.wait(3000)
            if self.export_tab.worker is not None and self.export_tab.worker.isRunning():
                self.export_tab.worker.wait(3000)
            self.marking_tab.shutdown()
            self.controller.close()
        except Exception:
            pass
        self.save_settings()
        super().closeEvent(event)

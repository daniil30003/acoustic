# -*- coding: utf-8 -*-
"""Главное окно."""

from pathlib import Path

from ..qt import QtWidgets, QtGui, Qt, QtCore, QAction
from ..io.csvio import CsvError
from ..audio.player import AudioPlayer
from .dialogs import ReportDialog
from .classes import ClassesTab
from .representatives import RepresentativesTab
from .marking import MarkingTab
from .sampling import SamplingTab
from .synth import SynthesisTab
from .export import ExportTab

CSV_KINDS = ["taxonomy", "representatives", "recordings", "markings"]


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.setWindowTitle("acustic")
        self.player = AudioPlayer(self)
        self._build_tabs()
        self._build_actions()
        self._build_menu()
        self._build_toolbar()
        self.statusBar()
        self._refresh()

    def _build_tabs(self):
        self.tabs = QtWidgets.QTabWidget()
        self.info = QtWidgets.QPlainTextEdit()
        self.info.setReadOnly(True)
        self.info.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.tabs.addTab(self.info, "Проект")

        self.classes_tab = ClassesTab(self.controller, self._refresh)
        self.reps_tab = RepresentativesTab(self.controller, self._refresh)
        self.marking_tab = MarkingTab(self.controller, self.player, self._refresh)
        self.sampling_tab = SamplingTab(self.controller, self._refresh)
        self.synth_tab = SynthesisTab(self.controller, self._refresh)
        self.export_tab = ExportTab(self.controller, self._refresh)

        self.tabs.addTab(self.classes_tab, "Классы")
        self.tabs.addTab(self.reps_tab, "Представители")
        self.tabs.addTab(self.marking_tab, "Записи и разметка")
        self.tabs.addTab(self.sampling_tab, "Выборка")
        self.tabs.addTab(self.synth_tab, "Синтез")
        self.tabs.addTab(self.export_tab, "Экспорт")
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
        self.act_undo.triggered.connect(self.on_undo)
        self.act_redo = QAction("Повторить", self)
        self.act_redo.setShortcut(QtGui.QKeySequence.Redo)
        self.act_redo.triggered.connect(self.on_redo)
        self.act_export = QAction("Экспорт CSV…", self)
        self.act_export.triggered.connect(self.on_export)
        self.act_env = QAction("Окружение", self)
        self.act_env.triggered.connect(self.on_env)
        self.act_about = QAction("О программе", self)
        self.act_about.triggered.connect(self.on_about)

        self.csv_actions = {}
        for kind in CSV_KINDS:
            action = QAction("Импорт {}.csv…".format(kind), self)
            action.triggered.connect(lambda checked=False, k=kind: self.on_import(k))
            self.csv_actions[kind] = action

    def _build_menu(self):
        menu = self.menuBar()
        m_project = menu.addMenu("Проект")
        m_project.addAction(self.act_new)
        m_project.addAction(self.act_open)
        m_project.addAction(self.act_save)
        m_project.addAction(self.act_close)
        m_project.addSeparator()
        m_project.addAction(self.act_quit)
        m_edit = menu.addMenu("Правка")
        m_edit.addAction(self.act_undo)
        m_edit.addAction(self.act_redo)
        m_csv = menu.addMenu("CSV")
        for kind in CSV_KINDS:
            m_csv.addAction(self.csv_actions[kind])
        m_csv.addSeparator()
        m_csv.addAction(self.act_export)
        m_help = menu.addMenu("Справка")
        m_help.addAction(self.act_env)
        m_help.addAction(self.act_about)

    def _build_toolbar(self):
        bar = self.addToolBar("Основная")
        bar.setMovable(False)
        bar.addAction(self.act_new)
        bar.addAction(self.act_open)
        bar.addAction(self.act_save)
        bar.addSeparator()
        bar.addAction(self.act_undo)
        bar.addAction(self.act_redo)
        bar.addSeparator()
        bar.addAction(self.act_export)
        spacer = QtWidgets.QWidget()
        spacer.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
        bar.addWidget(spacer)
        self.sound_button = QtWidgets.QToolButton()
        self.sound_button.setCheckable(True)
        self.sound_button.setText("Звук включён")
        self.sound_button.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.sound_button.toggled.connect(self._on_mute_toggled)
        bar.addWidget(self.sound_button)
        self.volume_slider = QtWidgets.QSlider(Qt.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(int(self.player.volume() * 100))
        self.volume_slider.setFixedWidth(110)
        self.volume_slider.valueChanged.connect(self._on_volume_changed)
        bar.addWidget(self.volume_slider)
        if not self.player.available:
            self.sound_button.setEnabled(False)
            self.volume_slider.setEnabled(False)
            self.sound_button.setText("Звук недоступен")
            self.sound_button.setToolTip(self.player.error_text or "нет аудио-бэкенда")
        elif not self.player.supports_volume:
            self.volume_slider.setEnabled(False)
            self.volume_slider.setToolTip(
                "Бэкенд {} не управляет громкостью из приложения".format(self.player.backend_name))

    def _refresh(self):
        opened = self.controller.is_open
        for act in [self.act_save, self.act_close, self.act_export] + list(self.csv_actions.values()):
            act.setEnabled(opened)
        self.act_undo.setEnabled(self.controller.can_undo)
        self.act_redo.setEnabled(self.controller.can_redo)
        self.setWindowTitle(self.controller.title())

        lines = []
        if not opened:
            lines.append("Проект не открыт.")
            lines.append("")
            lines.append("Создайте проект: Проект → Создать проект…")
        else:
            s = self.controller.stats()
            plan = self.controller.project.plan or {}
            done = len([j for j in self.controller.project.jobs if j.get("status") == "done"])
            lines.append("Проект      : " + self.controller.project.name)
            lines.append("Папка       : " + str(self.controller.folder))
            lines.append("")
            lines.append("Классов          : {}".format(s["classes"]))
            lines.append("Представителей   : {}".format(s["representatives"]))
            lines.append("Записей          : {}".format(s["recordings"]))
            lines.append("Отметок разметки : {}".format(s["markings"]))
            lines.append("Сцен в плане     : {}".format(len(plan.get("scenes", []))))
            lines.append("Готовых рендеров : {}".format(done))
            lines.append("")
            lines.append("Модель: класс -> представитель -> разметка на записи.")
        self.info.setPlainText("\n".join(lines))

        for tab in (self.classes_tab, self.reps_tab, self.marking_tab,
                    self.sampling_tab, self.synth_tab, self.export_tab):
            try:
                tab.refresh()
            except Exception as exc:
                self.statusBar().showMessage(
                    "Ошибка обновления вкладки {}: {}".format(type(tab).__name__, exc), 8000)

    def _on_tab_changed(self, *_):
        if self.tabs.currentWidget() is not self.marking_tab:
            self.player.stop()

    def _on_mute_toggled(self, checked):
        self.player.set_muted(checked)
        self.sound_button.setText("Звук выключен" if checked else "Звук включён")

    def _on_volume_changed(self, value):
        self.player.set_volume(value / 100.0)

    def on_new(self):
        folder = QtWidgets.QFileDialog.getExistingDirectory(self, "Папка для нового проекта")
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
        self._refresh()

    def on_open(self):
        folder = QtWidgets.QFileDialog.getExistingDirectory(self, "Папка проекта")
        if not folder:
            return
        try:
            self.controller.open(folder)
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка", str(exc))
            return
        self._refresh()

    def on_save(self):
        try:
            self.controller.save()
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка сохранения", str(exc))
            return
        self._refresh()

    def on_close_project(self):
        self.player.stop()
        self.controller.close()
        self._refresh()

    def on_undo(self):
        if self.controller.undo():
            self._refresh()

    def on_redo(self):
        if self.controller.redo():
            self._refresh()

    def on_import(self, kind):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Выберите {}.csv".format(kind), "", "CSV (*.csv);;Все файлы (*)")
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
        text = ("Python: {}\nПлатформа: {}\nQt бэкенд: {}\nВолна (pyqtgraph): {}\nЗвук: {}\n\nДвижки:\n{}").format(
            sys.version.split()[0], platform.platform(), BACKEND,
            "да" if HAVE_PYQTGRAPH else "нет",
            "да" if self.player.available else "нет",
            "\n".join("  " + e.describe() for e in registry.engines()))
        QtWidgets.QMessageBox.information(self, "Окружение", text)

    def on_about(self):
        QtWidgets.QMessageBox.about(
            self, "О программе",
            "acustic\n\nКласс -> представитель -> разметка на записи -> выборка -> синтез -> экспорт.")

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
        super().closeEvent(event)

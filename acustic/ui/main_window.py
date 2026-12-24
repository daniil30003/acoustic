# -*- coding: utf-8 -*-
"""Главное окно: меню, вкладки, тема, звук, память приложения."""

import math
from pathlib import Path

from ..qt import QtWidgets, QtGui, Qt, QtCore, QAction, exec_dialog
from ..io.csvio import CsvError
from ..io import sidecar, exporter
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
TAB_CLASSES, TAB_MARKING, TAB_SAMPLING, TAB_SYNTH, TAB_EXPORT, TAB_SUMMARY = range(6)


def _theme_icon(dark):
    """Иконка темы рисуется кодом: полумесяц для тёмной, солнце для светлой."""
    pixmap = QtGui.QPixmap(18, 18)
    pixmap.fill(Qt.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
    color = QtGui.QColor(theme.C["text"])
    painter.setPen(Qt.NoPen)
    painter.setBrush(color)
    if dark:
        moon = QtGui.QPainterPath()
        moon.addEllipse(QtCore.QRectF(3.0, 3.0, 12.0, 12.0))
        cut = QtGui.QPainterPath()
        cut.addEllipse(QtCore.QRectF(7.0, 1.0, 12.0, 12.0))
        painter.drawPath(moon.subtracted(cut))
    else:
        painter.drawEllipse(QtCore.QRectF(6.0, 6.0, 6.0, 6.0))
        painter.setPen(QtGui.QPen(color, 1.6))
        for step in range(8):
            angle = math.radians(step * 45.0)
            painter.drawLine(
                QtCore.QPointF(9.0 + 6.6 * math.cos(angle), 9.0 + 6.6 * math.sin(angle)),
                QtCore.QPointF(9.0 + 8.4 * math.cos(angle), 9.0 + 8.4 * math.sin(angle)))
    painter.end()
    return QtGui.QIcon(pixmap)


class StartupDialog(QtWidgets.QDialog):
    """Обязательный выбор проекта при старте: без проекта работать нельзя."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.choice = None
        self.setWindowTitle("acustic — выбор проекта")
        self.setMinimumWidth(420)
        layout = QtWidgets.QVBoxLayout(self)
        title = QtWidgets.QLabel("Чтобы начать работу, откройте проект")
        title.setProperty("role", "title")
        layout.addWidget(title)
        hint = QtWidgets.QLabel(
            "Работа без открытого проекта недоступна. Для быстрой демонстрации "
            "используйте встроенный пример «Образцы».")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addSpacing(8)
        self.btn_demo = QtWidgets.QPushButton("Демо-пример (Образцы)")
        self.btn_open = QtWidgets.QPushButton("Открыть проект…")
        self.btn_new = QtWidgets.QPushButton("Создать проект…")
        self.btn_exit = QtWidgets.QPushButton("Выход")
        for button in (self.btn_demo, self.btn_open, self.btn_new, self.btn_exit):
            button.setMinimumHeight(32)
            layout.addWidget(button)
        self.btn_demo.clicked.connect(lambda: self._pick("demo"))
        self.btn_open.clicked.connect(lambda: self._pick("open"))
        self.btn_new.clicked.connect(lambda: self._pick("new"))
        self.btn_exit.clicked.connect(self.reject)
        self.btn_demo.setDefault(True)

    def _pick(self, choice):
        self.choice = choice
        self.accept()


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, controller, settings=None):
        super().__init__()
        self.controller = controller
        self.settings = dict(app_settings.DEFAULTS if settings is None else settings)
        self.setWindowTitle("acustic")
        self._closing = False
        self._busy_lock = False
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

        self.tree_tab = TreeTab(self.controller, self._refresh)
        self.marking_tab = MarkingTab(self.controller, self.player, self._refresh)
        self.sampling_tab = SamplingTab(self.controller, self._refresh)
        self.synth_tab = SynthesisTab(self.controller, self._refresh)
        self.export_tab = ExportTab(self.controller, self._refresh)

        self.tabs.addTab(self.tree_tab, "Классы")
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
        self.act_demo = QAction("Демо-пример (Образцы)…", self)
        self.act_demo.triggered.connect(self.open_demo)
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
        self.menu_project.addAction(self.act_demo)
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
        self.statusBar()
        self.theme_button = QtWidgets.QToolButton()
        self.theme_button.setAutoRaise(True)
        self.theme_button.setIconSize(QtCore.QSize(18, 18))
        self.theme_button.clicked.connect(self.toggle_theme)
        self.menuBar().setCornerWidget(self.theme_button, Qt.TopRightCorner)
        self._sync_theme_ui()

    def _sync_theme_ui(self):
        dark = theme.name() == "dark"
        self.act_theme_light.setChecked(not dark)
        self.act_theme_dark.setChecked(dark)
        self.theme_button.setIcon(_theme_icon(dark))
        self.theme_button.setToolTip("Тема: {}. Переключить (Ctrl+Shift+T)".format(
            "тёмная" if dark else "светлая"))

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
        try:
            index = int(self.settings.get("last_tab", TAB_SUMMARY))
        except (TypeError, ValueError):
            index = TAB_SUMMARY
        if 0 <= index < self.tabs.count():
            self.tabs.setCurrentIndex(index)

    def _open_last_project(self):
        folder = self.settings.get("last_project") or ""
        if not folder or not Path(folder).is_dir() or not (Path(folder) / "project.json").is_file():
            return False
        try:
            self.controller.open(folder)
            sidecar.load_missing(self.controller)
        except Exception as exc:
            self.statusBar().showMessage("Не удалось открыть прошлый проект: {}".format(exc), 10000)
            self.settings["last_project"] = ""
            return False
        self._refresh()
        self.statusBar().showMessage("Открыт проект: " + Path(folder).name, 6000)
        return True

    def _rebuild_recent(self):
        self.menu_recent.clear()
        recent = self.settings.get("recent_projects") or []
        if not recent:
            action = self.menu_recent.addAction("(пусто)")
            action.setEnabled(False)
            return
        for entry in recent:
            path = app_settings.recent_path(entry)
            name = app_settings.recent_name(entry)
            action = self.menu_recent.addAction(name)
            action.setEnabled(Path(path).is_dir())
            action.triggered.connect(lambda checked=False, p=path: self.open_folder(p))

    # ---------- старт: без проекта работать нельзя ----------

    def startup_choose_project(self):
        while not self.controller.is_open:
            dialog = StartupDialog(self)
            if exec_dialog(dialog) != QtWidgets.QDialog.Accepted:
                return False
            choice = dialog.choice
            if choice == "demo":
                self.open_demo()
            elif choice == "open":
                self.on_open()
            elif choice == "new":
                self.on_new()
            else:
                return False
        return True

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
        else:
            data["last_project"] = ""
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

    # ---------- фоновые задачи ----------

    def _active_workers(self):
        workers = []
        for owner in (self.synth_tab, self.export_tab):
            worker = getattr(owner, "worker", None)
            if worker is not None and worker.isRunning():
                workers.append(worker)
        test_worker = getattr(self.synth_tab, "test_worker", None)
        if test_worker is not None and test_worker.isRunning():
            workers.append(test_worker)
        return workers

    def _cancel_workers(self):
        try:
            self.synth_tab.cancel()
        except Exception:
            pass
        try:
            self.export_tab.cancel()
        except Exception:
            pass

    def _wait_workers(self, timeout_ms=8000):
        """Отменяет задачи и ждёт их завершения; True — все остановлены."""
        self._cancel_workers()
        timer = QtCore.QElapsedTimer()
        timer.start()
        while self._active_workers() and timer.elapsed() < timeout_ms:
            QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 50)
            for worker in self._active_workers():
                try:
                    worker.wait(50)
                except Exception:
                    pass
        return not self._active_workers()

    def _guard_workers(self, action_text):
        if not self._active_workers():
            return True
        answer = QtWidgets.QMessageBox.question(
            self, "Идёт фоновая задача",
            "Сейчас выполняется рендер/экспорт/проверка движков.\n"
            "Остановить её и {}?".format(action_text),
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No)
        if answer != QtWidgets.QMessageBox.Yes:
            return False
        if not self._wait_workers(10000):
            QtWidgets.QMessageBox.warning(
                self, "Не удалось остановить",
                "Фоновая задача всё ещё завершается. Повторите через несколько секунд.")
            return False
        return True

    def _busy_dialog(self, text):
        dialog = QtWidgets.QProgressDialog(text, "", 0, 0, self)
        dialog.setWindowTitle("acustic")
        dialog.setWindowModality(Qt.WindowModal)
        dialog.setCancelButton(None)
        dialog.setMinimumDuration(0)
        dialog.setMinimumWidth(420)
        dialog.show()
        QtWidgets.QApplication.processEvents()
        return dialog

    # ---------- состояние ----------

    def _refresh(self):
        opened = self.controller.is_open
        has_plan = bool(opened and (self.controller.project.plan or {}).get("scenes"))
        if self._busy_lock:
            for act in ([self.act_new, self.act_open, self.act_demo, self.act_close,
                         self.act_save, self.act_export, self.act_undo, self.act_redo]
                        + list(self.csv_actions.values())):
                act.setEnabled(False)
        else:
            for act in [self.act_save, self.act_close] + list(self.csv_actions.values()):
                act.setEnabled(opened)
            self.act_export.setEnabled(opened and has_plan)
            self.act_undo.setEnabled(opened and self.controller.can_undo)
            self.act_redo.setEnabled(opened and self.controller.can_redo)
            for index in range(self.tabs.count()):
                self.tabs.setTabEnabled(index, opened)
            self.tabs.setTabEnabled(TAB_SYNTH, opened and has_plan)
            self.tabs.setTabEnabled(TAB_EXPORT, opened and has_plan)
            self.tabs.setTabToolTip(TAB_SYNTH, "" if (opened and has_plan) else
                                    "Сначала соберите план во вкладке «Выборка»")
            self.tabs.setTabToolTip(TAB_EXPORT, "" if (opened and has_plan) else
                                    "Сначала соберите план во вкладке «Выборка»")
            if not has_plan and self.tabs.currentIndex() in (TAB_SYNTH, TAB_EXPORT):
                self.tabs.setCurrentIndex(TAB_SAMPLING)
        self.act_undo.setToolTip(self.controller.undo_label() or "Отменить")
        self.act_redo.setToolTip(self.controller.redo_label() or "Повторить")
        self.setWindowTitle(self.controller.title())

        lines = []
        if not opened:
            lines.append("Проект не открыт.")
            lines.append("")
            lines.append("Работа без проекта недоступна.")
        else:
            s = self.controller.stats()
            plan = self.controller.project.plan or {}
            done = exporter.rendered_scene_count(self.controller)
            lines.append("Проект      : " + self.controller.project.name)
            lines.append("Папка       : " + str(self.controller.folder))
            lines.append("")
            lines.append("Групп            : {}".format(s["classes"]))
            lines.append("Классов          : {}".format(s["representatives"]))
            lines.append("Наборов          : {}".format(s.get("collections", 0)))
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
        if opened:
            try:
                sidecar.sync_all(self.controller)
            except Exception as exc:
                self.statusBar().showMessage("Не удалось сохранить рабочую разметку: {}".format(exc), 6000)

    def set_busy_lock(self, locked):
        """Блокирует смену проекта, вкладок и правки, пока идёт рендер/экспорт."""
        self._busy_lock = bool(locked)
        if not self._busy_lock:
            self._refresh()
            return
        for act in ([self.act_new, self.act_open, self.act_demo, self.act_close,
                     self.act_save, self.act_export, self.act_undo, self.act_redo]
                    + list(self.csv_actions.values())):
            act.setEnabled(False)
        current = self.tabs.currentIndex()
        for index in range(self.tabs.count()):
            self.tabs.setTabEnabled(index, index == current)

    def _on_tab_changed(self, *_):
        if self.tabs.currentWidget() is not self.marking_tab:
            self.player.stop()

    # ---------- проекты ----------

    def open_folder(self, folder):
        if not self._guard_workers("открыть другой проект"):
            return False
        self.player.stop()
        try:
            self.controller.open(folder)
            sidecar.load_missing(self.controller)
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка", str(exc))
            return False
        app_settings.push_recent(self.settings, folder)
        self.save_settings()
        self._refresh()
        self.statusBar().showMessage("Проект открыт: " + Path(folder).name, 6000)
        return True

    def open_demo(self):
        if not self._guard_workers("открыть демо-пример"):
            return False
        self.player.stop()
        from .. import demo
        dialog = self._busy_dialog("Подготовка демо-примера «Образцы»…")
        try:
            demo.create_demo_project(self.controller)
            app_settings.push_recent(self.settings, self.controller.folder)
            self.save_settings()
            self._refresh()
            self.statusBar().showMessage(
                "Открыт демо-пример: {}".format(self.controller.project.name), 6000)
            return True
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка демо-примера", str(exc))
            return False
        finally:
            dialog.close()

    def on_new(self):
        if not self._guard_workers("создать новый проект"):
            return False
        folder = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Папка для нового проекта", self._start_dir())
        if not folder:
            return False
        name, ok = QtWidgets.QInputDialog.getText(self, "Название проекта", "Название:",
                                                  text=Path(folder).name)
        if not ok:
            return False
        self.player.stop()
        try:
            self.controller.create(folder, name=name, demo=False)
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка", str(exc))
            return False
        app_settings.push_recent(self.settings, folder)
        self.save_settings()
        self._refresh()
        self.statusBar().showMessage("Создан проект: " + (name or Path(folder).name), 5000)
        return True

    def on_open(self):
        folder = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Папка проекта", self._start_dir())
        if folder:
            return self.open_folder(folder)
        return False

    def on_save(self):
        try:
            self.controller.save()
            sidecar.sync_all(self.controller)
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка сохранения", str(exc))
            return
        self.save_settings()
        self._refresh()
        self.statusBar().showMessage("Сохранено", 4000)

    def on_close_project(self):
        if not self._guard_workers("закрыть проект"):
            return
        self.player.stop()
        try:
            sidecar.sync_all(self.controller)
        except Exception:
            pass
        self.controller.close()
        self.settings["last_project"] = ""
        self.save_settings()
        self._refresh()
        if not self.startup_choose_project():
            self.close()

    def on_undo(self):
        if self.controller.undo():
            self._refresh()
            self.statusBar().showMessage("Отменено", 3000)

    def on_redo(self):
        if self.controller.redo():
            self._refresh()
            self.statusBar().showMessage("Повторено", 3000)

    def on_import(self, kind):
        if not self.controller.is_open:
            return
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Выберите {}.csv".format(kind), self._start_dir(), "CSV (*.csv);;Все файлы (*)")
        if not path:
            return
        dialog = self._busy_dialog("Чтение и проверка {}…".format(Path(path).name))
        try:
            report = self.controller.check_csv(kind, path)
        except CsvError as exc:
            dialog.close()
            QtWidgets.QMessageBox.critical(self, "Ошибка чтения", str(exc))
            return
        except Exception as exc:
            dialog.close()
            QtWidgets.QMessageBox.critical(self, "Ошибка", str(exc))
            return
        dialog.close()
        if ReportDialog.show_report("Проверка {}.csv".format(kind), report, self, allow_apply=True):
            dialog = self._busy_dialog("Применение {}…".format(Path(path).name))
            try:
                self.controller.apply_csv(kind, report)
            except Exception as exc:
                dialog.close()
                QtWidgets.QMessageBox.critical(self, "Ошибка импорта", str(exc))
                return
            finally:
                dialog.close()
            self._refresh()

    def on_export(self):
        if not self.controller.is_open:
            return
        if not (self.controller.project.plan or {}).get("scenes"):
            QtWidgets.QMessageBox.information(
                self, "План не собран", "Сначала соберите план во вкладке «Выборка».")
            return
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
            "\n".join("  " + e.describe() +
                      ("" if e.available() else " — " + (e.reason or "недоступен"))
                      for e in registry.engines()))
        QtWidgets.QMessageBox.information(self, "Окружение", text)

    def on_settings_path(self):
        QtWidgets.QMessageBox.information(
            self, "Настройки приложения",
            "Файл настроек:\n{}\n\nЗдесь хранятся последний проект, недавние, геометрия окна, "
            "тема и параметры звука.".format(app_settings.settings_path()))

    def on_about(self):
        QtWidgets.QMessageBox.about(
            self, "О программе",
            "acustic\n\nГруппы → классы → разметка на записи → выборка по группам → синтез → экспорт.")

    def closeEvent(self, event):
        if self._closing:
            event.accept()
            return
        self._closing = True
        try:
            if self._active_workers():
                if not self._wait_workers(10000):
                    self._closing = False
                    QtWidgets.QMessageBox.warning(
                        self, "Идёт остановка",
                        "Фоновая задача ещё завершается. Закрытие отложено — "
                        "попробуйте ещё раз через несколько секунд.")
                    event.ignore()
                    return
            self.player.stop()
            try:
                self.marking_tab.shutdown()
            except Exception:
                pass
            if self.controller.is_open:
                try:
                    sidecar.sync_all(self.controller)
                except Exception:
                    pass
                if (self.controller.project.plan or {}).get("scenes"):
                    try:
                        from ..synth.render import rebuild_index
                        rebuild_index(self.controller, 0.05, self.synth_tab._array_spec())
                    except Exception:
                        pass
                self.controller.close()
            self.save_settings()
        finally:
            self._closing = False
        event.accept()

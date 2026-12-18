# -*- coding: utf-8 -*-
"""
Вкладка «Экспорт»: сборка ZIP датасета через io/exporter (единый источник).

Ничего не запускается само и не открывает окон: список галочек, кнопка
«Собрать ZIP», журнал и путь архива внутри вкладки.
"""

import time
import zipfile
from pathlib import Path

from ..qt import QtWidgets, QtGui, QtCore, Qt, Signal
from ..io import exporter


class ExportWorker(QtCore.QThread):
    log = Signal(str)
    finished_ok = Signal(str, int)
    failed = Signal(str)

    def __init__(self, controller, selection, parent=None):
        super().__init__(parent)
        self._controller = controller
        self._selection = dict(selection)

    def run(self):
        try:
            controller = self._controller
            sizes = exporter.component_sizes(controller, self._selection)
            if sum(sizes.values()) <= 0:
                self.failed.emit("Нечего экспортировать: отметьте хотя бы один пункт "
                                 "и убедитесь, что есть результаты рендера.")
                return
            out_dir = Path(controller.folder) / "exports"
            out_dir.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y%m%d_%H%M%S")
            safe = "".join(ch if ch.isalnum() or ch in "-_" else "_"
                           for ch in controller.project.name)
            target = out_dir / "{}_export_{}.zip".format(safe or "project", stamp)

            def prog(done, total, name):
                self.log.emit("  + {} ({}/{})".format(name, done, total))

            path = exporter.build_zip(controller, self._selection, target, on_progress=prog)
            with zipfile.ZipFile(str(path)) as zf:
                count = len(zf.namelist())
            self.log.emit("")
            self.log.emit("Архив: {}".format(path))
            self.log.emit("Файлов: {}, размер: {:.1f} МБ".format(
                count, path.stat().st_size / 1048576.0))
            self.finished_ok.emit(str(path), count)
        except Exception as exc:
            self.failed.emit(str(exc))


class ExportTab(QtWidgets.QWidget):
    def __init__(self, controller, changed_callback, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.changed_callback = changed_callback
        self.worker = None
        self._build_ui()
        self.refresh()

    def _build_ui(self):
        root = QtWidgets.QHBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        splitter = QtWidgets.QSplitter(Qt.Horizontal)
        splitter.setChildrenCollapsible(False)
        root.addWidget(splitter, 1)
        left = QtWidgets.QWidget()
        left.setMinimumWidth(280)
        layout = QtWidgets.QVBoxLayout(left)
        layout.setContentsMargins(8, 8, 10, 8)
        title = QtWidgets.QLabel("Что положить в архив")
        title.setProperty("role", "title")
        layout.addWidget(title)
        self.checks = {}
        for key, _name, label in exporter.COMPONENTS:
            check = QtWidgets.QCheckBox(label)
            check.setChecked(True)
            self.checks[key] = check
            layout.addWidget(check)
        layout.addSpacing(8)
        self.btn_build = QtWidgets.QPushButton("Собрать ZIP")
        self.btn_open = QtWidgets.QPushButton("Открыть папку экспорта")
        layout.addWidget(self.btn_build)
        layout.addWidget(self.btn_open)
        layout.addStretch(1)
        splitter.addWidget(left)
        right = QtWidgets.QVBoxLayout()
        self.status_label = QtWidgets.QLabel("")
        self.status_label.setProperty("role", "muted")
        self.status_label.setWordWrap(True)
        right.addWidget(self.status_label)
        self.log_view = QtWidgets.QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        right.addWidget(self.log_view, 1)
        right_wrap = QtWidgets.QWidget()
        right_wrap.setLayout(right)
        splitter.addWidget(right_wrap)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([320, 900])
        self.btn_build.clicked.connect(self.build)
        self.btn_open.clicked.connect(self.open_folder)

    def refresh(self):
        if not self.controller.is_open:
            self.status_label.setText("Проект не открыт.")
            self.btn_build.setEnabled(False)
            return
        self.btn_build.setEnabled(self.worker is None or not self.worker.isRunning())
        count = exporter.rendered_scene_count(self.controller)
        scenes = len((self.controller.project.plan or {}).get("scenes", []))
        self.status_label.setText(
            "Сцен в плане: {}. Готовых рендеров на диске: {}. "
            "Архив собирается только по кнопке.".format(scenes, count))

    def build(self):
        if self.worker is not None and self.worker.isRunning():
            return
        selection = {key: check.isChecked() for key, check in self.checks.items()}
        self.log_view.clear()
        self.log_view.appendPlainText("Сборка архива…")
        self.worker = ExportWorker(self.controller, selection, parent=self)
        self.worker.log.connect(lambda text: self.log_view.appendPlainText(text))
        self.worker.finished_ok.connect(self._on_done)
        self.worker.failed.connect(self._on_fail)
        self.worker.start()
        self.btn_build.setEnabled(False)

    def _on_done(self, target, count):
        self.worker = None
        self.btn_build.setEnabled(True)
        self.status_label.setText("Готово: файлов {}, архив {}".format(count, target))
        self.changed_callback()

    def _on_fail(self, text):
        self.worker = None
        self.btn_build.setEnabled(True)
        self.log_view.appendPlainText("Ошибка: " + text)
        self.status_label.setText("Ошибка: " + text)

    def open_folder(self):
        if not self.controller.is_open:
            return
        out = Path(self.controller.folder) / "exports"
        out.mkdir(parents=True, exist_ok=True)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(out)))

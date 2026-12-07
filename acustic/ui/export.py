# -*- coding: utf-8 -*-
"""Вкладка «Экспорт»."""

from pathlib import Path

from ..qt import QtWidgets, QtGui, Qt, QtCore
from ..io import csvio, exporter
from ..worker import ZipWorker

PACK_WINDOWS = (
    "pip install pyinstaller\r\n"
    "pyinstaller packaging\\acustic.spec --noconfirm\r\n"
    "rem результат: dist\\acustic\\acustic.exe"
)
PACK_LINUX = (
    "pip install pyinstaller\n"
    "pyinstaller packaging/acustic.spec --noconfirm\n"
    "# результат: dist/acustic/acustic"
)
GPU_PLUGIN = (
    "pip install --no-index --find-links ./wheelhouse cupy-cuda12x gpurir\n"
    "python -m reverb_bridge --port 8765"
)

SINGLE_BUTTONS = [
    ("taxonomy.csv", "taxonomy", csvio.TAXONOMY_COLUMNS),
    ("representatives.csv", "representatives", csvio.REPRESENTATIVE_COLUMNS),
    ("recordings.csv", "recordings", csvio.RECORDING_COLUMNS),
    ("markings.csv", "markings", csvio.MARKING_COLUMNS),
    ("scenes.csv", "scenes", csvio.SCENE_COLUMNS),
    ("coverage.json", "coverage", None),
    ("project.json", "project", None),
]


class ExportTab(QtWidgets.QWidget):
    def __init__(self, controller, changed_callback, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.changed_callback = changed_callback
        self.worker = None
        self._loading = False
        self._checks = {}
        self._size_labels = {}
        self._build_ui()
        self.refresh()

    def _build_ui(self):
        root = QtWidgets.QHBoxLayout(self)
        left = QtWidgets.QVBoxLayout()

        group = QtWidgets.QGroupBox("Состав архива")
        layout = QtWidgets.QVBoxLayout(group)
        for key, name, description in exporter.COMPONENTS:
            row = QtWidgets.QHBoxLayout()
            check = QtWidgets.QCheckBox(name)
            check.setChecked(True)
            check.toggled.connect(self._on_selection_changed)
            size = QtWidgets.QLabel("—")
            size.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            size.setMinimumWidth(90)
            row.addWidget(check)
            row.addWidget(QtWidgets.QLabel(description), 1)
            row.addWidget(size)
            layout.addLayout(row)
            self._checks[key] = check
            self._size_labels[key] = size
        left.addWidget(group)

        target_group = QtWidgets.QGroupBox("Куда сохранить")
        target_layout = QtWidgets.QHBoxLayout(target_group)
        self.target_edit = QtWidgets.QLineEdit()
        browse = QtWidgets.QPushButton("Обзор…")
        browse.clicked.connect(self._browse)
        target_layout.addWidget(self.target_edit, 1)
        target_layout.addWidget(browse)
        left.addWidget(target_group)

        run_group = QtWidgets.QGroupBox("Сборка")
        run_layout = QtWidgets.QVBoxLayout(run_group)
        buttons = QtWidgets.QHBoxLayout()
        self.btn_build = QtWidgets.QPushButton("Собрать ZIP")
        self.btn_cancel = QtWidgets.QPushButton("Отменить")
        self.btn_cancel.setEnabled(False)
        buttons.addWidget(self.btn_build)
        buttons.addWidget(self.btn_cancel)
        buttons.addStretch(1)
        run_layout.addLayout(buttons)
        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, 100)
        run_layout.addWidget(self.progress)
        self.progress_label = QtWidgets.QLabel("готов к сборке")
        run_layout.addWidget(self.progress_label)
        left.addWidget(run_group)

        single = QtWidgets.QGroupBox("Отдельные файлы")
        single_layout = QtWidgets.QHBoxLayout(single)
        for label, key, _cols in SINGLE_BUTTONS:
            btn = QtWidgets.QPushButton(label)
            btn.setProperty("single", key)
            btn.clicked.connect(self._on_single)
            single_layout.addWidget(btn)
        single_layout.addStretch(1)
        left.addWidget(single)

        left_wrap = QtWidgets.QWidget()
        left_wrap.setLayout(left)
        left_wrap.setMaximumWidth(600)
        root.addWidget(left_wrap)

        right = QtWidgets.QVBoxLayout()
        renders_group = QtWidgets.QGroupBox("Результаты рендера")
        renders_layout = QtWidgets.QVBoxLayout(renders_group)
        self.renders_table = QtWidgets.QTableWidget()
        self.renders_table.setColumnCount(4)
        self.renders_table.setHorizontalHeaderLabels(["Файл", "Тип", "Размер", ""])
        self.renders_table.horizontalHeader().setStretchLastSection(True)
        renders_layout.addWidget(self.renders_table)
        open_folder = QtWidgets.QPushButton("Открыть папку renders")
        open_folder.clicked.connect(self._open_renders)
        renders_layout.addWidget(open_folder)
        right.addWidget(renders_group, 1)

        pack_group = QtWidgets.QGroupBox("Упаковка приложения")
        pack_layout = QtWidgets.QVBoxLayout(pack_group)
        pack_layout.addWidget(QtWidgets.QLabel(
            "Сборка исполняемого файла не обязательна: приложение работает из исходников."))
        for title, text in (("Windows", PACK_WINDOWS), ("Linux / Astra", PACK_LINUX),
                            ("GPU-плагин (офлайн)", GPU_PLUGIN)):
            label = QtWidgets.QLabel(title)
            font = label.font()
            font.setBold(True)
            pack_layout.addWidget(label)
            view = QtWidgets.QPlainTextEdit()
            view.setReadOnly(True)
            view.setPlainText(text)
            view.setMaximumHeight(60)
            view.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
            pack_layout.addWidget(view)
            copy = QtWidgets.QPushButton("Скопировать: " + title)
            copy.setProperty("copy_text", text)
            copy.clicked.connect(self._on_copy)
            pack_layout.addWidget(copy)
        right.addWidget(pack_group)

        right_wrap = QtWidgets.QWidget()
        right_wrap.setLayout(right)
        root.addWidget(right_wrap, 1)

        self.btn_build.clicked.connect(self.build)
        self.btn_cancel.clicked.connect(self.cancel)

    def refresh(self):
        self._loading = True
        try:
            opened = self.controller.is_open
            for check in self._checks.values():
                check.setEnabled(opened)
            self.btn_build.setEnabled(opened)
            if opened:
                if not self.target_edit.text():
                    default = self.controller.folder / "exports" / (
                        "acustic_" + self.controller.project.name.replace(" ", "_") + ".zip")
                    self.target_edit.setText(str(default))
                sizes = exporter.component_sizes(self.controller, self._selection())
                for key, _, _ in exporter.COMPONENTS:
                    self._size_labels[key].setText(_human_bytes(sizes.get(key, 0)))
                self._reload_renders()
            else:
                for key, _, _ in exporter.COMPONENTS:
                    self._size_labels[key].setText("—")
                self.renders_table.setRowCount(0)
        finally:
            self._loading = False

    def _selection(self):
        return {key: check.isChecked() for key, check in self._checks.items()}

    def _on_selection_changed(self, *_):
        if self._loading or not self.controller.is_open:
            return
        sizes = exporter.component_sizes(self.controller, self._selection())
        for key, _, _ in exporter.COMPONENTS:
            self._size_labels[key].setText(_human_bytes(sizes.get(key, 0)))

    def _reload_renders(self):
        rows = []
        for job in self.controller.project.jobs:
            if job.get("status") != "done":
                continue
            for key in ("wav", "events", "manifest"):
                path = (job.get("files") or {}).get(key)
                if path and Path(path).is_file():
                    rows.append((Path(path).name, key, Path(path).stat().st_size, path))
        self.renders_table.setRowCount(len(rows))
        for row, (name, kind, size, path) in enumerate(rows):
            for col, value in enumerate((name, kind, _human_bytes(size), "")):
                if col == 3:
                    continue
                item = QtWidgets.QTableWidgetItem(str(value))
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                self.renders_table.setItem(row, col, item)
            btn = QtWidgets.QPushButton("Открыть")
            btn.setProperty("open_path", path)
            btn.clicked.connect(self._on_open_file)
            self.renders_table.setCellWidget(row, 3, btn)
        self.renders_table.resizeColumnsToContents()

    def _browse(self):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Сохранить архив", self.target_edit.text() or "acustic.zip", "ZIP (*.zip)")
        if path:
            self.target_edit.setText(path)

    def build(self):
        if not self.controller.is_open:
            return
        target = self.target_edit.text().strip()
        if not target:
            QtWidgets.QMessageBox.warning(self, "Нет пути", "Укажите файл архива.")
            return
        selection = self._selection()
        if not any(selection.values()):
            QtWidgets.QMessageBox.warning(self, "Пусто", "Выберите хотя бы один компонент.")
            return
        self.controller.save()
        self.progress.setValue(0)
        self.worker = ZipWorker(self.controller, selection, target, self)
        self.worker.progress.connect(self._on_progress)
        self.worker.finished_ok.connect(self._on_zip_done)
        self.worker.failed.connect(self._on_zip_failed)
        self.worker.start()
        self.btn_build.setEnabled(False)
        self.btn_cancel.setEnabled(True)

    def cancel(self):
        if self.worker is not None and self.worker.isRunning():
            self.worker.terminate()
            self.progress_label.setText("отменено")
            self._reset_buttons()

    def _on_progress(self, done, total, name):
        self.progress.setMaximum(max(1, total))
        self.progress.setValue(done)
        self.progress_label.setText(name)

    def _on_zip_done(self, path):
        self.worker = None
        self._reset_buttons()
        size = Path(path).stat().st_size if Path(path).is_file() else 0
        self.progress_label.setText("готово: " + _human_bytes(size))
        QtWidgets.QMessageBox.information(self, "Архив готов", path)

    def _on_zip_failed(self, text):
        self.worker = None
        self._reset_buttons()
        self.progress_label.setText("ошибка")
        QtWidgets.QMessageBox.critical(self, "Ошибка сборки", text)

    def _reset_buttons(self):
        self.btn_build.setEnabled(self.controller.is_open)
        self.btn_cancel.setEnabled(False)

    def _on_single(self):
        key = self.sender().property("single")
        if not self.controller.is_open:
            return
        folder = QtWidgets.QFileDialog.getExistingDirectory(self, "Папка для выгрузки")
        if not folder:
            return
        project = self.controller.project
        import json as _json
        mapping = {
            "taxonomy": (csvio.TAXONOMY_COLUMNS, csvio.taxonomy_rows(project)),
            "representatives": (csvio.REPRESENTATIVE_COLUMNS, csvio.representative_rows(project)),
            "recordings": (csvio.RECORDING_COLUMNS, csvio.recording_rows(project)),
            "markings": (csvio.MARKING_COLUMNS, csvio.marking_rows(project)),
            "scenes": (csvio.SCENE_COLUMNS, csvio.scene_rows(project)),
        }
        try:
            if key in mapping:
                columns, rows = mapping[key]
                if not rows and key == "scenes":
                    QtWidgets.QMessageBox.warning(self, "Нет данных", "План сцен не собран.")
                    return
                csvio.write_table(Path(folder) / (key + ".csv"), columns, rows)
            elif key == "coverage":
                if not project.coverage:
                    QtWidgets.QMessageBox.warning(self, "Нет данных", "Отчёт покрытия пуст.")
                    return
                (Path(folder) / "coverage_report.json").write_text(
                    _json.dumps(project.coverage, ensure_ascii=False, indent=2), encoding="utf-8")
            elif key == "project":
                self.controller.save()
                import shutil
                shutil.copy2(self.controller.folder / "project.json", Path(folder) / "project.json")
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка", str(exc))

    def _open_renders(self):
        if not self.controller.is_open:
            return
        folder = self.controller.folder / "exports" / "renders"
        folder.mkdir(parents=True, exist_ok=True)
        _open_folder(folder)

    def _on_open_file(self):
        _open_folder(Path(self.sender().property("open_path")).parent)

    def _on_copy(self):
        clipboard = QtWidgets.QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.sender().property("copy_text"))


def _open_folder(folder):
    from ..qt import QtGui as _QtGui, QtCore as _QtCore
    _QtGui.QDesktopServices.openUrl(_QtCore.QUrl.fromLocalFile(str(folder)))


def _human_bytes(value):
    value = int(value or 0)
    if value < 1024:
        return "{} Б".format(value)
    if value < 1048576:
        return "{:.1f} КБ".format(value / 1024.0)
    if value < 1073741824:
        return "{:.2f} МБ".format(value / 1048576.0)
    return "{:.2f} ГБ".format(value / 1073741824.0)

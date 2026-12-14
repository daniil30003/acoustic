# -*- coding: utf-8 -*-
"""
Вкладка «Экспорт»: сборка ZIP из готовых результатов.

Ничего не запускается само и не открывает окон: список галочек, кнопка
«Собрать ZIP», журнал и путь архива внутри вкладки.
"""

import csv
import io
import json
import time
import zipfile
from pathlib import Path

from ..qt import QtWidgets, QtGui, QtCore, Signal
from ..sampling.coverage import coverage_text

SCENE_COLUMNS = ["scene_id", "scenario", "split", "room_x", "room_y", "room_z",
                 "reflect", "t60", "held_out", "representative_id", "recording_id",
                 "onset", "offset", "azimuth", "elevation", "distance", "motion",
                 "gain_db", "snr_db"]

MARKING_COLUMNS = ["recording_id", "representative_id", "label", "onset", "offset",
                   "confidence", "source", "note"]


class ExportWorker(QtCore.QThread):
    log = Signal(str)
    finished_ok = Signal(str, int)
    failed = Signal(str)

    def __init__(self, controller, selection, parent=None):
        super().__init__(parent)
        self._controller = controller
        self._selection = dict(selection)

    # ---------- содержимое ----------

    def _render_files(self):
        renders = Path(self._controller.folder) / "exports" / "renders"
        groups = {"wav": [], "mic": [], "events": [], "manifest": []}
        if not renders.is_dir():
            return groups
        for path in sorted(renders.iterdir()):
            name = path.name
            if name.endswith("_mic1.wav"):
                groups["mic"].append(path)
            elif name.endswith(".wav"):
                groups["wav"].append(path)
            elif name.endswith("_events.csv"):
                groups["events"].append(path)
            elif name.endswith("_manifest.json"):
                groups["manifest"].append(path)
        return groups

    def _markings_csv(self):
        project = self._controller.project
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(MARKING_COLUMNS)
        for mark in sorted(project.markings, key=lambda m: (m.recording_id, m.onset)):
            writer.writerow([mark.recording_id, mark.representative_id, mark.label,
                             "{:.3f}".format(mark.onset), "{:.3f}".format(mark.offset),
                             mark.confidence, mark.source, mark.note])
        return buffer.getvalue()

    def _scenes_csv(self):
        project = self._controller.project
        scenes = (project.plan or {}).get("scenes", [])
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(SCENE_COLUMNS)
        for scene in scenes:
            room = scene.get("room", {})
            dims = room.get("dims", [0, 0, 0])
            for source in scene.get("sources", []):
                doa = source.get("doa", {})
                writer.writerow([
                    scene.get("id", ""), "+".join(scene.get("classes", [])),
                    source.get("split", scene.get("split", "")),
                    "{:.2f}".format(dims[0]), "{:.2f}".format(dims[1]), "{:.2f}".format(dims[2]),
                    room.get("reflect", ""), room.get("t60", ""),
                    int(bool(room.get("held_out"))),
                    source.get("representative_id", ""), source.get("recording_id", ""),
                    source.get("onset", ""), source.get("offset", ""),
                    doa.get("azimuth", ""), doa.get("elevation", ""), doa.get("distance", ""),
                    source.get("motion", room.get("motion", "")),
                    source.get("gain_db", ""), scene.get("snr", ""),
                ])
        return buffer.getvalue()

    def _readme(self, names):
        project = self._controller.project
        stats = project.stats()
        lines = [
            "Датасет: {}".format(project.name),
            "Собран: {}".format(time.strftime("%Y-%m-%d %H:%M:%S")),
            "",
            "Классов: {}".format(stats["classes"]),
            "Представителей: {}".format(stats["representatives"]),
            "Записей: {}".format(stats["recordings"]),
            "Отметок разметки: {}".format(stats["markings"]),
            "Сцен в плане: {}".format(len((project.plan or {}).get("scenes", []))),
            "",
            "Состав архива:",
        ]
        lines.extend("  " + name for name in names)
        lines.append("")
        lines.append("Формат разметки сцен: onset/offset в секундах внутри файла сцены,")
        lines.append("azimuth в градусах по часовой от оси X, elevation вверх положительный.")
        return "\n".join(lines)

    # ---------- сборка ----------

    def run(self):
        try:
            controller = self._controller
            project = controller.project
            renders = self._render_files()
            entries = []

            for key in ("wav", "mic", "events", "manifest"):
                if self._selection.get(key):
                    for path in renders[key]:
                        entries.append(("renders/" + path.name, path.read_bytes()))
                        self.log.emit("  + renders/" + path.name)

            if self._selection.get("markings"):
                entries.append(("markings.csv", self._markings_csv().encode("utf-8")))
                self.log.emit("  + markings.csv")
            if self._selection.get("scenes"):
                entries.append(("scenes.csv", self._scenes_csv().encode("utf-8")))
                self.log.emit("  + scenes.csv")
            if self._selection.get("coverage") and project.coverage:
                entries.append(("coverage_report.json",
                                json.dumps(project.coverage, ensure_ascii=False,
                                           indent=2).encode("utf-8")))
                entries.append(("coverage.txt",
                                coverage_text(project.coverage).encode("utf-8")))
                self.log.emit("  + coverage_report.json, coverage.txt")
            if self._selection.get("readme"):
                entries.append(("README.txt",
                                self._readme([name for name, _ in entries]).encode("utf-8")))
                self.log.emit("  + README.txt")

            if not entries:
                self.failed.emit("Нечего экспортировать: отметьте хотя бы один пункт "
                                 "и убедитесь, что есть результаты рендера.")
                return

            out_dir = Path(controller.folder) / "exports"
            out_dir.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y%m%d_%H%M%S")
            safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in project.name)
            target = out_dir / "{}_export_{}.zip".format(safe or "project", stamp)
            with zipfile.ZipFile(str(target), "w", zipfile.ZIP_DEFLATED) as zf:
                for name, data in entries:
                    zf.writestr(name, data)
            self.log.emit("")
            self.log.emit("Архив: {}".format(target))
            self.log.emit("Файлов: {}, размер: {:.1f} МБ".format(
                len(entries), target.stat().st_size / 1048576.0))
            self.finished_ok.emit(str(target), len(entries))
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

        left = QtWidgets.QWidget()
        left.setFixedWidth(330)
        layout = QtWidgets.QVBoxLayout(left)
        layout.setContentsMargins(8, 8, 10, 8)

        title = QtWidgets.QLabel("Что положить в архив")
        title.setProperty("role", "title")
        layout.addWidget(title)

        self.checks = {}
        for key, label, default in (
                ("wav", "WAV рендеров (4 канала)", True),
                ("mic", "Превью одного микрофона", True),
                ("events", "Разметка сцен (events.csv)", True),
                ("manifest", "manifest.json каждой сцены", True),
                ("markings", "Разметка записей (markings.csv)", True),
                ("scenes", "План целиком (scenes.csv)", True),
                ("coverage", "Отчёт о покрытии", True),
                ("readme", "README.txt", True)):
            check = QtWidgets.QCheckBox(label)
            check.setChecked(default)
            self.checks[key] = check
            layout.addWidget(check)

        layout.addSpacing(8)
        self.btn_build = QtWidgets.QPushButton("Собрать ZIP")
        self.btn_open = QtWidgets.QPushButton("Открыть папку экспорта")
        layout.addWidget(self.btn_build)
        layout.addWidget(self.btn_open)
        layout.addStretch(1)
        root.addWidget(left)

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
        root.addWidget(right_wrap, 1)

        self.btn_build.clicked.connect(self.build)
        self.btn_open.clicked.connect(self.open_folder)

    def refresh(self):
        if not self.controller.is_open:
            self.status_label.setText("Проект не открыт.")
            self.btn_build.setEnabled(False)
            return
        self.btn_build.setEnabled(self.worker is None or not self.worker.isRunning())
        renders = Path(self.controller.folder) / "exports" / "renders"
        count = len([p for p in renders.glob("*.wav")]) if renders.is_dir() else 0
        scenes = len((self.controller.project.plan or {}).get("scenes", []))
        self.status_label.setText(
            "Сцен в плане: {}. Файлов рендера на диске: {}. "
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

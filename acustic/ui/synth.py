# -*- coding: utf-8 -*-
"""Вкладка «Синтез»: движок, параметры, очередь, результаты."""

from pathlib import Path

from ..qt import QtWidgets, QtGui, Qt, QtCore
from ..synth import registry
from ..worker import RenderWorker


class SynthesisTab(QtWidgets.QWidget):
    def __init__(self, controller, changed_callback, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.changed_callback = changed_callback
        self.worker = None
        self._loading = False
        self._param_spins = {}
        self._build_ui()
        self.refresh()

    # ---------- интерфейс ----------

    def _build_ui(self):
        root = QtWidgets.QHBoxLayout(self)

        left = QtWidgets.QScrollArea()
        left.setWidgetResizable(True)
        left.setMinimumWidth(340)
        left.setMaximumWidth(420)
        panel = QtWidgets.QWidget()
        form = QtWidgets.QVBoxLayout(panel)

        group_engine = QtWidgets.QGroupBox("Движок")
        engine_layout = QtWidgets.QVBoxLayout(group_engine)
        self.engine_list = QtWidgets.QListWidget()
        self.engine_list.setMaximumHeight(170)
        self.engine_list.currentRowChanged.connect(self._on_engine_selected)
        engine_layout.addWidget(self.engine_list)
        self.engine_info = QtWidgets.QLabel("")
        self.engine_info.setWordWrap(True)
        engine_layout.addWidget(self.engine_info)
        form.addWidget(group_engine)

        group_common = QtWidgets.QGroupBox("Аудио")
        common = QtWidgets.QFormLayout(group_common)
        self.combo_sr = QtWidgets.QComboBox()
        for value in (16000, 22050, 24000, 32000, 44100, 48000):
            self.combo_sr.addItem("{} Гц".format(value), value)
        self.spin_ir = self._float(0.3, 4.0, 0.1, 1)
        self.spin_gain = self._float(-24.0, 6.0, 0.5, 1)
        self.spin_noise = self._float(-90.0, -10.0, 1.0, 0)
        self.spin_radius = self._float(0.02, 0.30, 0.01, 2)
        self.spin_segments = self._int(1, 8, 1)
        common.addRow("Частота:", self.combo_sr)
        common.addRow("Длина IR, с:", self.spin_ir)
        common.addRow("Общий gain, dB:", self.spin_gain)
        common.addRow("Фоновый шум, dB:", self.spin_noise)
        common.addRow("Радиус массива, м:", self.spin_radius)
        common.addRow("Сегментов движения:", self.spin_segments)
        form.addWidget(group_common)

        group_params = QtWidgets.QGroupBox("Параметры движка")
        self.params_form = QtWidgets.QFormLayout(group_params)
        form.addWidget(group_params)

        group_run = QtWidgets.QGroupBox("Запуск")
        run_layout = QtWidgets.QFormLayout(group_run)
        self.spin_count = self._int(1, 200, 1)
        self.spin_offset = self._int(0, 100000, 1)
        run_layout.addRow("Сцен рендерить:", self.spin_count)
        run_layout.addRow("Смещение в плане:", self.spin_offset)
        buttons = QtWidgets.QHBoxLayout()
        self.btn_run = QtWidgets.QPushButton("Запустить синтез")
        self.btn_cancel = QtWidgets.QPushButton("Отменить")
        self.btn_cancel.setEnabled(False)
        buttons.addWidget(self.btn_run)
        buttons.addWidget(self.btn_cancel)
        run_layout.addRow(buttons)
        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, 100)
        run_layout.addRow(self.progress)
        self.progress_label = QtWidgets.QLabel("готов к запуску")
        run_layout.addRow(self.progress_label)
        form.addWidget(group_run)

        form.addStretch(1)
        left.setWidget(panel)
        root.addWidget(left)

        right = QtWidgets.QVBoxLayout()
        self.log_view = QtWidgets.QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumHeight(170)
        self.log_view.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        right.addWidget(self.log_view)

        self.results_table = QtWidgets.QTableWidget()
        self.results_table.setColumnCount(6)
        self.results_table.setHorizontalHeaderLabels(
            ["Сцена", "Движок", "Статус", "Размер", "Время, мс", "Действия"])
        self.results_table.horizontalHeader().setStretchLastSection(True)
        right.addWidget(self.results_table, 1)
        right_wrap = QtWidgets.QWidget()
        right_wrap.setLayout(right)
        root.addWidget(right_wrap, 1)

        self.btn_run.clicked.connect(self.run)
        self.btn_cancel.clicked.connect(self.cancel)
        self.combo_sr.currentIndexChanged.connect(self._on_common_changed)
        for spin in (self.spin_ir, self.spin_gain, self.spin_noise, self.spin_radius, self.spin_segments):
            spin.valueChanged.connect(self._on_common_changed)

    def _int(self, low, high, step):
        spin = QtWidgets.QSpinBox()
        spin.setRange(low, high)
        spin.setSingleStep(step)
        return spin

    def _float(self, low, high, step, decimals):
        spin = QtWidgets.QDoubleSpinBox()
        spin.setRange(low, high)
        spin.setSingleStep(step)
        spin.setDecimals(decimals)
        return spin

    # ---------- состояние ----------

    def refresh(self):
        self._loading = True
        try:
            self._reload_engines()
            self._reload_common()
            self._reload_params()
            self._reload_results()
            self._update_run_state()
        finally:
            self._loading = False

    def _reload_engines(self):
        self.engine_list.clear()
        current = self.controller.project.synth.engine if self.controller.is_open else "builtin"
        select_row = 0
        for row, engine in enumerate(registry.engines()):
            mark = "" if engine.available() else "  [недоступен]"
            self.engine_list.addItem(engine.title + mark)
            item = self.engine_list.item(row)
            item.setData(Qt.UserRole, engine.id)
            if not engine.available():
                flags = item.flags() & ~Qt.ItemIsEnabled
                item.setFlags(flags)
            if engine.id == current and engine.available():
                select_row = row
        self.engine_list.setCurrentRow(select_row)
        self._show_engine_info()

    def _show_engine_info(self):
        item = self.engine_list.currentItem()
        if item is None:
            return
        engine = registry.get(item.data(Qt.UserRole))
        if engine is None:
            return
        text = engine.description
        if not engine.available() and engine.reason:
            text += "\n\nПричина: " + engine.reason
        self.engine_info.setText(text)

    def _on_engine_selected(self, row):
        if self._loading or not self.controller.is_open:
            return
        item = self.engine_list.item(row)
        if item is None:
            return
        engine_id = item.data(Qt.UserRole)
        engine = registry.get(engine_id)
        if engine is None or not engine.available():
            return
        self.controller.project.synth.engine = engine_id
        self.controller.save()
        self._show_engine_info()
        self._reload_params()

    def _reload_common(self):
        if not self.controller.is_open:
            return
        synth = self.controller.project.synth
        index = self.combo_sr.findData(int(synth.sample_rate))
        if index >= 0:
            self.combo_sr.setCurrentIndex(index)
        self.spin_ir.setValue(float(synth.ir_duration))
        self.spin_gain.setValue(float(synth.gain_db))
        self.spin_noise.setValue(float(synth.noise_db))
        self.spin_radius.setValue(float(self.controller.project.room.mic_radius))
        self.spin_segments.setValue(int(synth.motion_segments))

    def _reload_params(self):
        while self.params_form.rowCount():
            self.params_form.removeRow(0)
        self._param_spins = {}
        if not self.controller.is_open:
            return
        engine = registry.get(self.controller.project.synth.engine) or registry.get("builtin")
        synth = self.controller.project.synth
        for spec in engine.params_schema():
            spin = self._int(spec["min"], spec["max"], spec["step"]) if float(spec["step"]).is_integer() \
                else self._float(spec["min"], spec["max"], spec["step"], 2)
            value = getattr(synth, spec["key"], None)
            if value is None:
                value = synth.extra.get(spec["key"], spec.get("default", spec["min"]))
            spin.setValue(float(value))
            spin.valueChanged.connect(lambda _v, key=spec["key"]: self._on_param_changed(key))
            self.params_form.addRow(spec["label"] + ":", spin)
            self._param_spins[spec["key"]] = spin

    def _reload_results(self):
        self.results_table.setRowCount(0)
        if not self.controller.is_open:
            return
        jobs = list(reversed(self.controller.project.jobs))
        self.results_table.setRowCount(len(jobs))
        for row, job in enumerate(jobs):
            values = [job.get("scene_id", ""), job.get("engine", ""), job.get("status", ""),
                      _human_bytes(job.get("bytes", 0)), str(job.get("ms", 0)), ""]
            for col, value in enumerate(values):
                if col == 5:
                    continue
                item = QtWidgets.QTableWidgetItem(str(value))
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                if col == 0:
                    item.setData(Qt.UserRole, job.get("id"))
                if col == 2:
                    color = {"done": QtGui.QColor(21, 128, 61),
                             "error": QtGui.QColor(185, 28, 28),
                             "cancelled": QtGui.QColor(161, 98, 7)}.get(job.get("status"))
                    if color:
                        item.setForeground(color)
                self.results_table.setItem(row, col, item)
            box = QtWidgets.QWidget()
            layout = QtWidgets.QHBoxLayout(box)
            layout.setContentsMargins(2, 2, 2, 2)
            for label, action in (("Играть", "play"), ("WAV", "wav"), ("CSV", "csv"), ("Удалить", "del")):
                btn = QtWidgets.QPushButton(label)
                btn.setProperty("job_action", action)
                btn.setProperty("job_id", job.get("id"))
                btn.clicked.connect(self._on_result_button)
                layout.addWidget(btn)
            layout.addStretch(1)
            self.results_table.setCellWidget(row, 5, box)
        self.results_table.resizeColumnsToContents()

    def _update_run_state(self):
        running = self.worker is not None and self.worker.isRunning()
        has_plan = bool(self.controller.is_open and (self.controller.project.plan or {}).get("scenes"))
        self.btn_run.setEnabled(self.controller.is_open and has_plan and not running)
        self.btn_cancel.setEnabled(running)
        if not has_plan and self.controller.is_open:
            self.progress_label.setText("нет плана — соберите его на вкладке «Выборка»")

    # ---------- обработчики ----------

    def _on_common_changed(self, *_):
        if self._loading or not self.controller.is_open:
            return
        synth = self.controller.project.synth
        synth.sample_rate = int(self.combo_sr.currentData() or 24000)
        synth.ir_duration = float(self.spin_ir.value())
        synth.gain_db = float(self.spin_gain.value())
        synth.noise_db = float(self.spin_noise.value())
        synth.motion_segments = int(self.spin_segments.value())
        self.controller.project.room.mic_radius = float(self.spin_radius.value())
        self.controller.save()

    def _on_param_changed(self, key):
        if self._loading or not self.controller.is_open:
            return
        synth = self.controller.project.synth
        spin = self._param_spins.get(key)
        if spin is None:
            return
        if hasattr(synth, key):
            setattr(synth, key, spin.value())
        else:
            synth.extra[key] = spin.value()
        self.controller.save()

    def _build_cfg(self):
        synth = self.controller.project.synth
        engine = registry.get(synth.engine) or registry.get("builtin")
        cfg = {
            "sample_rate": int(synth.sample_rate),
            "ir_duration": float(synth.ir_duration),
            "gain_db": float(synth.gain_db),
            "noise_db": float(synth.noise_db),
            "mic_radius": float(self.controller.project.room.mic_radius),
            "motion_segments": int(synth.motion_segments),
            "engine_params": dict(synth.extra),
        }
        for spec in engine.params_schema():
            key = spec["key"]
            value = getattr(synth, key, None)
            if value is None:
                value = synth.extra.get(key, spec.get("default", spec["min"]))
            cfg["engine_params"][key] = value
        return cfg, engine

    def run(self):
        if not self.controller.is_open:
            return
        scenes = (self.controller.project.plan or {}).get("scenes", [])
        if not scenes:
            QtWidgets.QMessageBox.warning(self, "Нет плана", "Сначала соберите план на вкладке «Выборка».")
            return
        offset = int(self.spin_offset.value())
        count = int(self.spin_count.value())
        selected = scenes[offset:offset + count]
        if not selected:
            QtWidgets.QMessageBox.warning(self, "Нет сцен", "Проверьте смещение и количество.")
            return
        cfg, engine = self._build_cfg()
        if not engine.available():
            QtWidgets.QMessageBox.critical(self, "Движок недоступен", engine.reason or engine.title)
            return
        self.log_view.clear()
        self.progress.setValue(0)
        self.worker = RenderWorker(self.controller, engine, cfg, selected, self)
        self.worker.progress.connect(self._on_progress)
        self.worker.log.connect(self._on_log)
        self.worker.job_added.connect(lambda _job: self._reload_results())
        self.worker.finished_all.connect(self._on_finished)
        self.worker.start()
        self._update_run_state()

    def cancel(self):
        if self.worker is not None and self.worker.isRunning():
            self.worker.request_cancel()
            self.progress_label.setText("отмена…")

    def _on_progress(self, done, total, text):
        self.progress.setMaximum(max(1, total))
        self.progress.setValue(done)
        self.progress_label.setText(text)

    def _on_log(self, text):
        self.log_view.appendPlainText(text)

    def _on_finished(self, ok, message):
        self.worker = None
        self.progress_label.setText(message)
        self._reload_results()
        self._update_run_state()
        self.changed_callback()

    def _on_result_button(self):
        button = self.sender()
        action = button.property("job_action")
        job_id = button.property("job_id")
        job = next((j for j in self.controller.project.jobs if j.get("id") == job_id), None)
        if job is None:
            return
        files = job.get("files", {})
        if action == "play":
            wav = files.get("wav")
            if not wav or not Path(wav).is_file():
                QtWidgets.QMessageBox.warning(self, "Нет файла", "WAV не найден.")
                return
            preview = self._downmix(wav, job)
            if preview:
                from ..audio.player import AudioPlayer
                player = AudioPlayer(self)
                player.set_volume(0.8)
                player.play(pview_path(preview))
                self._preview_player = player
        elif action == "wav":
            _open_file(files.get("wav"))
        elif action == "csv":
            _open_file(files.get("events"))
        elif action == "del":
            for key in ("wav", "events", "manifest"):
                path = files.get(key)
                if path:
                    try:
                        Path(path).unlink()
                    except OSError:
                        pass
            self.controller.project.jobs = [j for j in self.controller.project.jobs if j.get("id") != job_id]
            self.controller.save()
            self._reload_results()

    def _downmix(self, wav_path, job):
        import numpy as np
        from ..audio.wavio import read_wav
        try:
            audio = read_wav(wav_path)
        except Exception as exc:
            QtWidgets.QMessageBox.warning(self, "Ошибка", str(exc))
            return None
        data = audio.data
        preview = self.controller.folder / "exports" / "renders" / (job["scene_id"] + ".preview.wav")
        left = data[0::4] if data.size else data
        right = data[1::4] if data.size else data
        # read_wav сводит к моно, поэтому берём исходные каналы напрямую
        import wave
        with wave.open(str(wav_path), "rb") as wf:
            channels = wf.getnchannels()
            frames = wf.getnframes()
            raw = wf.readframes(frames)
            width = wf.getsampwidth()
        arr = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
        arr = arr.reshape(-1, channels)
        stereo = np.empty(arr.shape[0] * 2, dtype=np.float32)
        stereo[0::2] = (arr[:, 0] + arr[:, 2]) * 0.5
        stereo[1::2] = (arr[:, 1] + arr[:, 3]) * 0.5
        from .synth_wavwrite import write_stereo
        write_stereo(preview, stereo, audio.sample_rate)
        return preview


def pview_path(preview):
    return preview


def _open_file(path):
    if not path:
        return
    from ..qt import QtGui as _QtGui, QtCore as _QtCore
    _QtGui.QDesktopServices.openUrl(_QtCore.QUrl.fromLocalFile(str(path)))


def _human_bytes(value):
    value = int(value or 0)
    if value < 1024:
        return "{} Б".format(value)
    if value < 1048576:
        return "{:.1f} КБ".format(value / 1024.0)
    return "{:.2f} МБ".format(value / 1048576.0)

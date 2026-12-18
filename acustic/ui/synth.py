# -*- coding: utf-8 -*-
"""
Вкладка «Синтез»: рендер сцен плана выбранным движком и их проверка.

Ничего не запускается само. Прогресс виден всегда: полоса, подпись и статус
в таблице. Ошибки движков честные, без подмен.
"""

import time
from pathlib import Path

from ..qt import QtWidgets, QtGui, Qt, QtCore, Signal
from .volume import VolumeControl

SYN_TIPS = {
    "engine": "Симуляторы комнаты из simulators/: pyroom (CPU), "
              "gpurir (GPU), ism_custom (предподсчёт + онлайн).",
    "rate": "Частота результата. 16000 хватает для проб и быстрее считает.",
    "ir": "Длина импульса комнаты: длиннее — больше хвоста и больше счёта.",
    "radius": "Радиус тетраэдра микрофонов: влияет на разницу между каналами.",
    "segments": "Сколько отрезков движения считать. 1 — звук стоит на месте.",
    "noise": "Уровень фонового шума в дБ. −46 — едва слышный фон.",
    "gain": "Общее усиление результата, чтобы не было клиппинга.",
    "order": "Порядок отражений ISM: больше — длиннее и точнее эхо, но медленнее.",
}


def _tip(widget, key):
    widget.setToolTip(SYN_TIPS.get(key, ""))


def _engine_by_id(engine_id):
    from ..synth import registry
    for engine in registry.engines():
        if engine.id == engine_id:
            return engine
    return None


def _test_scene(controller):
    project = controller.project
    for rep in project.representatives:
        markings = project.markings_of_representative(rep.id)
        if not markings:
            continue
        mark = markings[0]
        rec = project.find_recording(mark.recording_id)
        if rec is None:
            continue
        onset = mark.onset
        offset = min(mark.offset, onset + 1.5)
        if offset - onset < 0.3:
            continue
        return {
            "id": "engine_test",
            "classes": [rep.class_id] if rep.class_id else [],
            "split": "train",
            "room": {"id": "test", "cell": "test", "dims": [5.0, 4.0, 2.8],
                     "reflect": 0.5, "t60": 0.3, "abs6": [0.5] * 6,
                     "motion": "static", "held_out": False},
            "sources": [{
                "representative_id": rep.id,
                "class_id": rep.class_id,
                "recording_id": rec.id,
                "onset": 0.2, "offset": round(0.2 + (offset - onset), 3),
                "clip_onset": onset,
                "gain_db": 0.0,
                "path": [[2.5, 2.0, 1.4]],
                "position": [2.5, 2.0, 1.4],
                "motion": "static",
                "doa": {"azimuth": 0.0, "elevation": 0.0, "distance": 1.0},
                "split": "train",
            }],
            "duration": 2.0, "seed": 1, "snr": 20.0,
        }
    return None


class RenderWorker(QtCore.QThread):
    progress = Signal(int, int, str)
    log = Signal(str)
    done_all = Signal(dict)

    def __init__(self, controller, engine_id, cfg, scenes, parent=None):
        super().__init__(parent)
        self._controller = controller
        self._engine_id = engine_id
        self._cfg = cfg
        self._scenes = list(scenes)
        self._cancel = False

    def request_cancel(self):
        self._cancel = True

    def run(self):
        from ..synth.render import SceneRenderer, write_events_csv, write_manifest, renders_dir
        from ..synth.wavwrite import write_wav

        engine = _engine_by_id(self._engine_id)
        out = renders_dir(self._controller)
        results = {"ok": 0, "errors": [], "files": []}

        for index, scene in enumerate(self._scenes):
            if self._cancel:
                results["errors"].append("остановлено пользователем")
                break
            self.progress.emit(index, len(self._scenes),
                               "Сцена {} из {}: {}".format(index + 1, len(self._scenes), scene["id"]))
            try:
                if engine is None or not engine.available():
                    raise RuntimeError(getattr(engine, "reason", "") or
                                       "движок {} недоступен".format(self._engine_id))
                result = SceneRenderer(self._controller, engine, self._cfg).render(scene)
            except Exception as exc:
                results["errors"].append("{}: {}".format(scene["id"], exc))
                self.log.emit("{}: ошибка: {}".format(scene["id"], exc))
                self.progress.emit(index + 1, len(self._scenes),
                                   "{}: ошибка: {}".format(scene["id"], exc))
                continue

            wav = out / (scene["id"] + ".wav")
            preview = out / (scene["id"] + "_mic1.wav")
            events = out / (scene["id"] + "_events.csv")
            manifest = out / (scene["id"] + "_manifest.json")
            write_wav(wav, result["channels"], result["sample_rate"])
            write_wav(preview, [result["channels"][0]], result["sample_rate"])
            names = {r.id: r.name for r in self._controller.project.representatives}
            write_events_csv(events, scene, self._cfg.get("time_step"),
                             result["sample_rate"], names)
            write_manifest(manifest, scene, self._cfg, getattr(engine, "id", ""),
                           {"wav": wav, "events": events, "manifest": manifest},
                           result["sample_rate"], names)
            results["ok"] += 1
            results["files"].append(str(preview))
            self.progress.emit(index + 1, len(self._scenes),
                               "{}: готово ({})".format(scene["id"], getattr(engine, "id", "")))

        self.done_all.emit(results)


class EngineTestWorker(QtCore.QThread):
    log = Signal(str)
    done = Signal(str)

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._controller = controller

    def run(self):
        from ..synth import registry
        from ..synth.render import SceneRenderer

        scene = _test_scene(self._controller) if self._controller.is_open else None
        cfg = {"sample_rate": 8000, "ir_duration": 0.3, "mic_radius": 0.05,
               "motion_segments": 1, "noise_db": -60.0, "gain_db": -6.0,
               "engine_params": {"max_order": 4, "tail_density": 300}}
        ok_count = 0
        total = 0
        for engine in registry.engines():
            total += 1
            engine_id = getattr(engine, "id", "?")
            try:
                available = engine.available()
                reason = "" if available else (getattr(engine, "reason", "") or "недоступен")
            except Exception as exc:
                available, reason = False, str(exc)
            if not available:
                self.log.emit("{}: недоступен — {}".format(engine_id, reason))
                continue
            if scene is None:
                self.log.emit("{}: доступен, тест пропущен (нужен проект с разметкой)".format(engine_id))
                ok_count += 1
                continue
            started = time.perf_counter()
            try:
                SceneRenderer(self._controller, engine, cfg).render(scene)
                ok_count += 1
                self.log.emit("{}: тестовый рендер за {:.2f} с — работает".format(
                    engine_id, time.perf_counter() - started))
            except Exception as exc:
                self.log.emit("{}: доступен, но рендер не смог — {}".format(engine_id, exc))
        self.done.emit("Движков всего: {}, работают: {}".format(total, ok_count))


class SynthesisTab(QtWidgets.QWidget):
    def __init__(self, controller, changed_callback, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.changed_callback = changed_callback
        self.worker = None
        self.test_worker = None
        self._loading = False
        self._build_ui()
        self.refresh()

    def _row(self, layout, label_text, widget, tip_key=None):
        row = QtWidgets.QHBoxLayout()
        label = QtWidgets.QLabel(label_text)
        label.setMinimumWidth(170)
        row.addWidget(label)
        row.addWidget(widget, 1)
        layout.addLayout(row)
        if tip_key:
            _tip(widget, tip_key)
        return row

    def _build_ui(self):
        root = QtWidgets.QHBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(10)

        splitter = QtWidgets.QSplitter(Qt.Horizontal)
        splitter.setChildrenCollapsible(False)
        root.addWidget(splitter, 1)

        left = QtWidgets.QWidget()
        left.setMinimumWidth(320)
        lay = QtWidgets.QVBoxLayout(left)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        self.engine_combo = QtWidgets.QComboBox()
        self._row(lay, "Движок комнаты:", self.engine_combo, "engine")

        self.rate_combo = QtWidgets.QComboBox()
        for value in (8000, 16000, 22050, 24000, 44100):
            self.rate_combo.addItem("{} Гц".format(value), value)
        self.rate_combo.setCurrentIndex(1)
        self._row(lay, "Частота результата:", self.rate_combo, "rate")

        self.spin_ir = QtWidgets.QDoubleSpinBox()
        self.spin_ir.setRange(0.1, 4.0)
        self.spin_ir.setDecimals(2)
        self.spin_ir.setValue(0.8)
        self.spin_ir.setSuffix(" с")
        self._row(lay, "Длина импульса:", self.spin_ir, "ir")

        self.spin_radius = QtWidgets.QDoubleSpinBox()
        self.spin_radius.setRange(0.01, 0.3)
        self.spin_radius.setDecimals(3)
        self.spin_radius.setValue(0.05)
        self.spin_radius.setSuffix(" м")
        self._row(lay, "Радиус микрофонов:", self.spin_radius, "radius")

        self.spin_segments = QtWidgets.QSpinBox()
        self.spin_segments.setRange(1, 24)
        self.spin_segments.setValue(1)
        self._row(lay, "Отрезков движения:", self.spin_segments, "segments")

        self.spin_noise = QtWidgets.QSpinBox()
        self.spin_noise.setRange(-90, 0)
        self.spin_noise.setValue(-46)
        self.spin_noise.setSuffix(" дБ")
        self._row(lay, "Фоновый шум:", self.spin_noise, "noise")

        self.spin_gain = QtWidgets.QSpinBox()
        self.spin_gain.setRange(-24, 6)
        self.spin_gain.setValue(-3)
        self.spin_gain.setSuffix(" дБ")
        self._row(lay, "Общее усиление:", self.spin_gain, "gain")

        self.spin_order = QtWidgets.QSpinBox()
        self.spin_order.setRange(1, 15)
        self.spin_order.setValue(10)
        self._row(lay, "Отражений от стен:", self.spin_order, "order")

        lay.addSpacing(10)

        count_row = QtWidgets.QHBoxLayout()
        self.spin_count = QtWidgets.QSpinBox()
        self.spin_count.setRange(1, 500)
        self.spin_count.setValue(3)
        count_row.addWidget(QtWidgets.QLabel("Сцен за раз:"))
        count_row.addWidget(self.spin_count, 1)
        lay.addLayout(count_row)

        self.btn_render_some = QtWidgets.QPushButton("Рендерить первые N сцен")
        self.btn_render_all = QtWidgets.QPushButton("Рендерить весь план")
        self.btn_test = QtWidgets.QPushButton("Проверить движки")
        self.btn_cancel = QtWidgets.QPushButton("Остановить")
        self.btn_open = QtWidgets.QPushButton("Открыть папку результатов")
        self.btn_listen = QtWidgets.QPushButton("Прослушать выбранную (микрофон 1)")
        for button in (self.btn_render_some, self.btn_render_all, self.btn_test,
                       self.btn_cancel, self.btn_open, self.btn_listen):
            lay.addWidget(button)
        self.volume = VolumeControl()
        lay.addWidget(self.volume)
        lay.addStretch(1)
        splitter.addWidget(left)

        right = QtWidgets.QVBoxLayout()
        right.setSpacing(6)
        self.progress_label = QtWidgets.QLabel("Заданий нет")
        self.progress_label.setWordWrap(True)
        right.addWidget(self.progress_label)
        self.progress_bar = QtWidgets.QProgressBar()
        self.progress_bar.setRange(0, 1)
        self.progress_bar.setValue(0)
        self.progress_bar.setMinimumHeight(18)
        right.addWidget(self.progress_bar)

        self.job_table = QtWidgets.QTableWidget()
        self.job_table.setColumnCount(3)
        self.job_table.setHorizontalHeaderLabels(["Сцена", "Статус", "Файл"])
        self.job_table.horizontalHeader().setStretchLastSection(True)
        right.addWidget(self.job_table, 1)

        self.log_view = QtWidgets.QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumHeight(150)
        self.log_view.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        right.addWidget(self.log_view)

        right_wrap = QtWidgets.QWidget()
        right_wrap.setLayout(right)
        splitter.addWidget(right_wrap)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([380, 900])

        self.btn_render_some.clicked.connect(lambda: self.start(limit=self.spin_count.value()))
        self.btn_render_all.clicked.connect(lambda: self.start(limit=None))
        self.btn_test.clicked.connect(self.test_engines)
        self.btn_cancel.clicked.connect(self.cancel)
        self.btn_open.clicked.connect(self.open_folder)
        self.btn_listen.clicked.connect(self.listen_selected)
        self.engine_combo.currentIndexChanged.connect(self._on_param_changed)
        self.rate_combo.currentIndexChanged.connect(self._on_param_changed)
        for spin in (self.spin_ir, self.spin_radius, self.spin_segments,
                     self.spin_noise, self.spin_gain, self.spin_order):
            spin.valueChanged.connect(self._on_param_changed)

    def refresh(self):
        self._loading = True
        try:
            self._load_controls()
            self._reload_engines()
            self._update_buttons()
            self._bind_volume()
        finally:
            self._loading = False

    def _reload_engines(self):
        from ..synth import registry
        current = (self.controller.project.synth.engine
                   if self.controller.is_open else self.engine_combo.currentData())
        self.engine_combo.blockSignals(True)
        self.engine_combo.clear()
        chosen = None
        for engine in registry.engines():
            engine_id = getattr(engine, "id", "")
            try:
                ok = engine.available()
                reason = "" if ok else (getattr(engine, "reason", "") or "недоступен")
            except Exception as exc:
                ok, reason = False, str(exc)
            label = engine.describe() if hasattr(engine, "describe") else engine_id
            if not ok:
                label += "  (недоступен)"
            self.engine_combo.addItem(label, engine_id)
            index = self.engine_combo.count() - 1
            self.engine_combo.setItemData(index, reason or label, Qt.ToolTipRole)
            if engine_id == current or (chosen is None and ok):
                chosen = engine_id
        if chosen:
            index = self.engine_combo.findData(chosen)
            self.engine_combo.setCurrentIndex(max(0, index))
        self.engine_combo.blockSignals(False)

    def _load_controls(self):
        if not self.controller.is_open:
            return
        spec = self.controller.project.synth
        rate = int(spec.sample_rate)
        index = self.rate_combo.findData(rate)
        if index < 0:
            self.rate_combo.addItem("{} Гц".format(rate), rate)
            index = self.rate_combo.count() - 1
        self.rate_combo.setCurrentIndex(index)
        self.spin_ir.setValue(float(spec.ir_duration))
        self.spin_radius.setValue(float(getattr(spec, "mic_radius", 0.05)))
        self.spin_segments.setValue(int(spec.motion_segments))
        self.spin_noise.setValue(int(round(float(spec.noise_db))))
        self.spin_gain.setValue(int(round(float(spec.gain_db))))
        self.spin_order.setValue(int(spec.max_order))

    def _on_param_changed(self, *_):
        if self._loading or not self.controller.is_open:
            return
        spec = self.controller.project.synth
        spec.engine = self.engine_combo.currentData() or spec.engine
        spec.sample_rate = int(self.rate_combo.currentData() or 16000)
        spec.ir_duration = float(self.spin_ir.value())
        spec.mic_radius = float(self.spin_radius.value())
        spec.motion_segments = int(self.spin_segments.value())
        spec.noise_db = float(self.spin_noise.value())
        spec.gain_db = float(self.spin_gain.value())
        spec.max_order = int(self.spin_order.value())
        self.controller.touch(clear_plan=False)

    def _bind_volume(self):
        player = getattr(self.window(), "player", None)
        if player is not None:
            self.volume.bind(player)

    def _cfg(self):
        return {
            "sample_rate": int(self.rate_combo.currentData() or 16000),
            "ir_duration": float(self.spin_ir.value()),
            "mic_radius": float(self.spin_radius.value()),
            "motion_segments": int(self.spin_segments.value()),
            "noise_db": float(self.spin_noise.value()),
            "gain_db": float(self.spin_gain.value()),
            "engine_params": {"max_order": int(self.spin_order.value())},
        }

    def _scenes(self, limit=None):
        scenes = (self.controller.project.plan or {}).get("scenes", []) \
            if self.controller.is_open else []
        return scenes if limit is None else scenes[:limit]

    def _update_buttons(self):
        running = self.worker is not None and self.worker.isRunning()
        testing = self.test_worker is not None and self.test_worker.isRunning()
        opened = self.controller.is_open
        self.btn_render_some.setEnabled(opened and not running)
        self.btn_render_all.setEnabled(opened and not running)
        self.btn_test.setEnabled(not testing)
        self.btn_cancel.setEnabled(running)
        self.btn_listen.setEnabled(self.job_table.currentRow() >= 0)
        if not running and not testing:
            if not opened:
                self.progress_label.setText("Проект не открыт.")
            elif not self._scenes():
                self.progress_label.setText("Плана нет — соберите его во вкладке «Выборка», "
                                            "затем вернитесь сюда.")

    def start(self, limit=None):
        if self.worker is not None and self.worker.isRunning():
            return
        scenes = self._scenes(limit)
        if not scenes:
            self.progress_label.setText("Сцен нет — сначала соберите план во вкладке «Выборка».")
            return
        engine_id = self.engine_combo.currentData()
        engine = _engine_by_id(engine_id)
        if engine is not None and not engine.available():
            reason = getattr(engine, "reason", "")
            self.log_view.appendPlainText("Движок {} недоступен: {}".format(engine_id, reason))
            self.progress_label.setText("Движок недоступен: " + reason)
            return
        self.job_table.setRowCount(len(scenes))
        for row, scene in enumerate(scenes):
            for col, value in enumerate((scene["id"], "в очереди", "")):
                item = QtWidgets.QTableWidgetItem(value)
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                if col == 2:
                    item.setData(Qt.UserRole, scene["id"])
                self.job_table.setItem(row, col, item)
        self.progress_bar.setRange(0, len(scenes))
        self.progress_bar.setValue(0)
        self.progress_label.setText("Сцена 1 из {}: старт".format(len(scenes)))
        self.log_view.clear()
        self.worker = RenderWorker(self.controller, engine_id, self._cfg(), scenes, parent=self)
        self.worker.progress.connect(self._on_progress)
        self.worker.log.connect(lambda text: self.log_view.appendPlainText(text))
        self.worker.done_all.connect(self._on_done)
        self.worker.start()
        self._update_buttons()

    def test_engines(self):
        if self.test_worker is not None and self.test_worker.isRunning():
            return
        self.log_view.clear()
        self.log_view.appendPlainText("Проверка движков…")
        self.progress_label.setText("Проверка движков…")
        self.test_worker = EngineTestWorker(self.controller, parent=self)
        self.test_worker.log.connect(lambda text: self.log_view.appendPlainText(text))
        self.test_worker.done.connect(self._on_test_done)
        self.test_worker.start()
        self._update_buttons()

    def _on_test_done(self, summary):
        self.test_worker = None
        self.log_view.appendPlainText(summary)
        self.progress_label.setText(summary)
        self._update_buttons()

    def _on_progress(self, index, total, text):
        self.progress_bar.setValue(index)
        self.progress_label.setText(text)
        if 0 <= index < self.job_table.rowCount():
            self.job_table.setItem(index, 1,
                                   QtWidgets.QTableWidgetItem(text.split(": ", 1)[-1]))

    def _on_done(self, results):
        from ..synth.render import renders_dir
        out = renders_dir(self.controller)
        for row in range(self.job_table.rowCount()):
            item = self.job_table.item(row, 2)
            scene_id = item.data(Qt.UserRole) if item else ""
            preview = out / (scene_id + "_mic1.wav")
            status = self.job_table.item(row, 1).text()
            if status.startswith("готово") and preview.is_file():
                self.job_table.setItem(row, 2, QtWidgets.QTableWidgetItem(preview.name))
                fresh = self.job_table.item(row, 2)
                if fresh is not None:
                    fresh.setData(Qt.UserRole, str(preview))
        self.progress_bar.setValue(self.progress_bar.maximum())
        summary = "Готово сцен: {}".format(results["ok"])
        if results["errors"]:
            summary += ", ошибок: {}".format(len(results["errors"]))
        self.progress_label.setText(summary)
        self.log_view.appendPlainText(summary)
        self.worker = None
        self._update_buttons()
        self.changed_callback()

    def cancel(self):
        if self.worker is not None and self.worker.isRunning():
            self.worker.request_cancel()

    def open_folder(self):
        from ..synth.render import renders_dir
        if not self.controller.is_open:
            return
        out = renders_dir(self.controller)
        out.mkdir(parents=True, exist_ok=True)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(out)))

    def listen_selected(self):
        row = self.job_table.currentRow()
        if row < 0:
            return
        item = self.job_table.item(row, 2)
        path = item.data(Qt.UserRole) if item else ""
        if not path or not Path(path).is_file():
            self.progress_label.setText("Файл ещё не создан — сначала рендер.")
            return
        window = self.window()
        player = getattr(window, "player", None)
        if player is None:
            return
        player.play(path)

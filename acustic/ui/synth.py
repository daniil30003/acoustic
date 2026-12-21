# -*- coding: utf-8 -*-
"""
Вкладка «Синтез»: параметры зависят от движка, рендеры лежат по папкам движков,
сравнение работает для любого числа движков.
"""

import time
from pathlib import Path

from ..qt import QtWidgets, QtGui, Qt, QtCore, Signal
from .volume import VolumeControl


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
        offset = min(mark.offset, mark.onset + 1.5)
        if offset - mark.onset < 0.3:
            continue
        return {
            "id": "engine_test", "classes": [rep.class_id] if rep.class_id else [],
            "split": "train",
            "room": {"id": "test", "cell": "test", "dims": [5.0, 4.0, 2.8],
                     "reflect": 0.5, "t60": 0.3, "abs6": [0.5] * 6,
                     "motion": "static", "held_out": False},
            "sources": [{
                "representative_id": rep.id, "class_id": rep.class_id,
                "recording_id": rec.id, "onset": 0.2,
                "offset": round(0.2 + (offset - mark.onset), 3),
                "clip_onset": mark.onset, "gain_db": 0.0,
                "path": [[2.5, 2.0, 1.4]], "position": [2.5, 2.0, 1.4],
                "motion": "static",
                "doa": {"azimuth": 0.0, "elevation": 0.0, "distance": 1.0},
                "split": "train"}],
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
        self._cfg = dict(cfg)
        self._scenes = list(scenes)
        self._cancel = False

    def request_cancel(self):
        self._cancel = True

    def run(self):
        from ..synth.render import SceneRenderer, write_events_csv, renders_dir
        from ..synth.wavwrite import write_wav

        engine = _engine_by_id(self._engine_id)
        out = renders_dir(self._controller, self._engine_id)
        names = {r.id: r.name for r in self._controller.project.representatives}
        results = {"ok": 0, "errors": [], "engine": self._engine_id}
        for index, scene in enumerate(self._scenes):
            if self._cancel:
                results["errors"].append("остановлено пользователем")
                break
            self.progress.emit(index, len(self._scenes),
                               "{}: сцена {} из {}".format(self._engine_id, index + 1,
                                                           len(self._scenes)))
            try:
                if engine is None or not engine.available():
                    raise RuntimeError(getattr(engine, "reason", "") or
                                       "движок {} недоступен".format(self._engine_id))
                result = SceneRenderer(self._controller, engine, self._cfg).render(scene)
            except Exception as exc:
                results["errors"].append("{}: {}".format(scene["id"], exc))
                self.log.emit("{}: ошибка: {}".format(scene["id"], exc))
                self.progress.emit(index + 1, len(self._scenes),
                                   "{}: ошибка".format(scene["id"]))
                continue
            wav = out / (scene["id"] + ".wav")
            preview = out / (scene["id"] + "_mic1.wav")
            events = out / (scene["id"] + ".csv")
            write_wav(wav, result["channels"], result["sample_rate"])
            write_wav(preview, [result["channels"][0]], result["sample_rate"])
            from ..synth.render import array_setup
            _mics, anchor, _spec = array_setup(scene, self._cfg)
            write_events_csv(events, scene, self._cfg.get("time_step"),
                             result["sample_rate"], names, anchor)
            results["ok"] += 1
            self.progress.emit(index + 1, len(self._scenes),
                               "{}: готово".format(scene["id"]))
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
               "motion_segments": 1, "gain_db": -6.0, "engine_params": {"max_order": 4}}
        ok_count = total = 0
        for engine in registry.engines():
            total += 1
            ident = getattr(engine, "id", "?")
            try:
                available = engine.available()
                reason = "" if available else (getattr(engine, "reason", "") or "недоступен")
            except Exception as exc:
                available, reason = False, str(exc)
            if not available:
                self.log.emit("{}: недоступен — {}".format(ident, reason))
                continue
            if scene is None:
                self.log.emit("{}: доступен, тест пропущен (нужен проект с разметкой)".format(ident))
                ok_count += 1
                continue
            started = time.perf_counter()
            try:
                SceneRenderer(self._controller, engine, cfg).render(scene)
                ok_count += 1
                self.log.emit("{}: тестовый рендер за {:.2f} с".format(
                    ident, time.perf_counter() - started))
            except Exception as exc:
                self.log.emit("{}: доступен, но рендер не смог — {}".format(ident, exc))
        self.done.emit("Движков: {}, работают: {}".format(total, ok_count))


class SynthesisTab(QtWidgets.QWidget):
    def __init__(self, controller, changed_callback, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.changed_callback = changed_callback
        self.worker = None
        self.test_worker = None
        self._loading = False
        self._engine_queue = []
        self._param_widgets = {}
        self._compare_buttons = []
        self._build_ui()
        self.refresh()

    def _row(self, layout, label_text, widget):
        row = QtWidgets.QHBoxLayout()
        label = QtWidgets.QLabel(label_text)
        label.setMinimumWidth(170)
        row.addWidget(label)
        row.addWidget(widget, 1)
        layout.addLayout(row)
        return row

    def _build_ui(self):
        root = QtWidgets.QHBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(10)
        splitter = QtWidgets.QSplitter(Qt.Horizontal)
        splitter.setChildrenCollapsible(False)
        root.addWidget(splitter, 1)

        left = QtWidgets.QScrollArea()
        left.setWidgetResizable(True)
        left.setFrameShape(QtWidgets.QFrame.NoFrame)
        left.setMinimumWidth(330)
        panel = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(panel)
        lay.setContentsMargins(0, 0, 8, 0)
        lay.setSpacing(6)

        self.engine_combo = QtWidgets.QComboBox()
        self._row(lay, "Движок комнаты:", self.engine_combo)

        self.rate_combo = QtWidgets.QComboBox()
        self.rate_combo.setEditable(True)
        self.rate_combo.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
        for value in (8000, 16000, 22050, 24000, 32000, 44100, 48000, 96000):
            self.rate_combo.addItem(str(value), value)
        self.rate_combo.setValidator(QtGui.QIntValidator(1000, 384000, self))
        self._row(lay, "Частота результата, Гц:", self.rate_combo)

        self.spin_ir = QtWidgets.QDoubleSpinBox()
        self.spin_ir.setRange(0.1, 4.0)
        self.spin_ir.setDecimals(2)
        self.spin_ir.setSuffix(" с")
        self._row(lay, "Длина импульса:", self.spin_ir)

        self.array_combo = QtWidgets.QComboBox()
        self._row(lay, "Микрофонный массив:", self.array_combo)
        self.spin_scale = QtWidgets.QDoubleSpinBox()
        self.spin_scale.setRange(0.05, 20.0)
        self.spin_scale.setDecimals(2)
        self.spin_scale.setSingleStep(0.1)
        self.spin_scale.setValue(1.0)
        self._row(lay, "Масштаб массива:", self.spin_scale)
        self.btn_array = QtWidgets.QPushButton("Настроить массив…")
        lay.addWidget(self.btn_array)

        self.spin_segments = QtWidgets.QSpinBox()
        self.spin_segments.setRange(1, 24)
        self._row(lay, "Отрезков движения:", self.spin_segments)

        self.spin_gain = QtWidgets.QSpinBox()
        self.spin_gain.setRange(-24, 6)
        self.spin_gain.setSuffix(" дБ")
        self._row(lay, "Общее усиление:", self.spin_gain)

        self.params_box = QtWidgets.QGroupBox("Параметры движка")
        self.params_form = QtWidgets.QFormLayout(self.params_box)
        lay.addWidget(self.params_box)

        count_row = QtWidgets.QHBoxLayout()
        self.spin_count = QtWidgets.QSpinBox()
        self.spin_count.setRange(1, 500)
        self.spin_count.setValue(3)
        count_row.addWidget(QtWidgets.QLabel("Сцен за раз:"))
        count_row.addWidget(self.spin_count, 1)
        lay.addLayout(count_row)

        self.btn_render_some = QtWidgets.QPushButton("Рендерить первые N сцен")
        self.btn_render_all = QtWidgets.QPushButton("Рендерить весь план")
        self.btn_render_every = QtWidgets.QPushButton("Рендерить всеми движками")
        self.btn_test = QtWidgets.QPushButton("Проверить движки")
        self.btn_cancel = QtWidgets.QPushButton("Остановить")
        self.btn_open = QtWidgets.QPushButton("Открыть папку результатов")
        for button in (self.btn_render_some, self.btn_render_all, self.btn_render_every,
                       self.btn_test, self.btn_cancel, self.btn_open):
            lay.addWidget(button)
        self.volume = VolumeControl()
        lay.addWidget(self.volume)
        lay.addStretch(1)
        left.setWidget(panel)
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
        self.job_table.setHorizontalHeaderLabels(["Сцена", "Статус", "Движок"])
        self.job_table.horizontalHeader().setStretchLastSection(True)
        right.addWidget(self.job_table, 1)

        compare = QtWidgets.QGroupBox("Сравнение движков")
        cmp_layout = QtWidgets.QVBoxLayout(compare)
        pick = QtWidgets.QHBoxLayout()
        self.compare_scene = QtWidgets.QComboBox()
        pick.addWidget(QtWidgets.QLabel("Сцена:"))
        pick.addWidget(self.compare_scene, 1)
        pick.addWidget(QtWidgets.QLabel("с позиции, с:"))
        self.compare_pos = QtWidgets.QDoubleSpinBox()
        self.compare_pos.setRange(0.0, 3600.0)
        self.compare_pos.setDecimals(2)
        self.compare_pos.setSingleStep(0.1)
        pick.addWidget(self.compare_pos)
        self.btn_compare_stop = QtWidgets.QPushButton("Стоп")
        pick.addWidget(self.btn_compare_stop)
        cmp_layout.addLayout(pick)
        self.compare_row = QtWidgets.QHBoxLayout()
        cmp_layout.addLayout(self.compare_row)
        self.compare_hint = QtWidgets.QLabel("")
        self.compare_hint.setProperty("role", "muted")
        cmp_layout.addWidget(self.compare_hint)
        right.addWidget(compare)

        self.log_view = QtWidgets.QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumHeight(140)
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
        self.btn_render_every.clicked.connect(self.render_every_engine)
        self.btn_test.clicked.connect(self.test_engines)
        self.btn_cancel.clicked.connect(self.cancel)
        self.btn_open.clicked.connect(self.open_folder)
        self.btn_compare_stop.clicked.connect(self._compare_stop)
        self.compare_scene.currentIndexChanged.connect(lambda *_: self._reload_compare_buttons())
        self.engine_combo.currentIndexChanged.connect(self._on_engine_changed)
        self.array_combo.currentIndexChanged.connect(self._on_param_changed)
        self.btn_array.clicked.connect(self.edit_array)
        self.spin_scale.valueChanged.connect(self._on_param_changed)
        self.rate_combo.currentIndexChanged.connect(self._on_param_changed)
        for spin in (self.spin_ir, self.spin_segments, self.spin_gain):
            spin.valueChanged.connect(self._on_param_changed)

    # ---------- параметры ----------

    def refresh(self):
        self._loading = True
        try:
            self._load_controls()
            self._reload_arrays()
            self._reload_engines()
            self._reload_params()
            self._update_buttons()
            self._bind_volume()
            self._reload_compare()
        finally:
            self._loading = False

    def _bind_volume(self):
        player = getattr(self.window(), "player", None)
        if player is not None:
            self.volume.bind(player)

    def _load_controls(self):
        if not self.controller.is_open:
            return
        spec = self.controller.project.synth
        self.rate_combo.setEditText(str(int(spec.sample_rate)))
        self.spin_ir.setValue(float(spec.ir_duration))
        self.spin_scale.setValue(float(getattr(spec, "mic_scale", 1.0)))
        self.spin_segments.setValue(int(spec.motion_segments))
        self.spin_gain.setValue(int(round(float(spec.gain_db))))

    def _reload_engines(self):
        from ..synth import registry
        current = (self.controller.project.synth.engine
                   if self.controller.is_open else self.engine_combo.currentData())
        self.engine_combo.blockSignals(True)
        self.engine_combo.clear()
        chosen = None
        for engine in registry.engines():
            ident = getattr(engine, "id", "")
            try:
                ok = engine.available()
                reason = "" if ok else (getattr(engine, "reason", "") or "недоступен")
            except Exception as exc:
                ok, reason = False, str(exc)
            label = engine.describe()
            if not ok:
                label += "  (недоступен)"
            self.engine_combo.addItem(label, ident)
            index = self.engine_combo.count() - 1
            self.engine_combo.setItemData(index, reason or label, Qt.ToolTipRole)
            if ident == current or (chosen is None and ok):
                chosen = ident
        if chosen:
            self.engine_combo.setCurrentIndex(max(0, self.engine_combo.findData(chosen)))
        self.engine_combo.blockSignals(False)

    def _stored_params(self, ident):
        if not self.controller.is_open:
            return {}
        store = getattr(self.controller.project.synth, "per_engine", None)
        if store is None:
            store = {}
            self.controller.project.synth.per_engine = store
        return dict(store.get(ident, {}))

    def _reload_params(self):
        while self.params_form.rowCount():
            self.params_form.removeRow(0)
        self._param_widgets = {}
        ident = self.engine_combo.currentData()
        engine = _engine_by_id(ident)
        schema = engine.params_schema() if engine is not None else []
        stored = self._stored_params(ident)
        self.params_box.setVisible(bool(schema))
        for item in schema:
            key = item["key"]
            value = stored.get(key, item.get("default"))
            if item.get("kind") == "int":
                widget = QtWidgets.QSpinBox()
                widget.setRange(int(item.get("min", 0)), int(item.get("max", 100)))
                widget.setSingleStep(int(item.get("step", 1)))
                widget.setValue(int(value or 0))
            elif item.get("kind") == "bool":
                widget = QtWidgets.QCheckBox()
                widget.setChecked(bool(value))
            else:
                widget = QtWidgets.QDoubleSpinBox()
                widget.setRange(float(item.get("min", 0.0)), float(item.get("max", 1.0)))
                widget.setSingleStep(float(item.get("step", 0.1)))
                widget.setDecimals(int(item.get("decimals", 2)))
                widget.setValue(float(value or 0.0))
                if item.get("zero"):
                    widget.setSpecialValueText(item["zero"])
            widget.setEnabled(engine is None or engine.available())
            self.params_form.addRow(item.get("label", key) + ":", widget)
            self._param_widgets[key] = widget
            if isinstance(widget, QtWidgets.QCheckBox):
                widget.toggled.connect(self._on_param_changed)
            else:
                widget.valueChanged.connect(self._on_param_changed)

    def _engine_params(self):
        out = {}
        for key, widget in self._param_widgets.items():
            out[key] = bool(widget.isChecked()) if isinstance(widget, QtWidgets.QCheckBox) \
                else widget.value()
        return out

    def _on_engine_changed(self, *_):
        self._reload_params()
        self._on_param_changed()

    def _on_param_changed(self, *_):
        if self._loading or not self.controller.is_open:
            return
        spec = self.controller.project.synth
        ident = self.engine_combo.currentData()
        if ident:
            spec.engine = ident
        spec.sample_rate = self._rate_value()
        spec.ir_duration = float(self.spin_ir.value())
        spec.mic_array_id = self.array_combo.currentData() or "tetra4"
        spec.mic_scale = float(self.spin_scale.value())
        spec.mic_radius = 0.05 * float(self.spin_scale.value())
        spec.motion_segments = int(self.spin_segments.value())
        spec.gain_db = float(self.spin_gain.value())
        if not hasattr(spec, "per_engine") or spec.per_engine is None:
            spec.per_engine = {}
        if ident:
            spec.per_engine[ident] = self._engine_params()
        self.controller.touch(clear_plan=False)

    def _rate_value(self):
        text = self.rate_combo.currentText().strip().replace(" ", "")
        try:
            value = int(text)
        except ValueError:
            value = int(self.rate_combo.currentData() or 16000)
        return max(1000, min(384000, value))

    def _reload_arrays(self):
        from ..synth.arrays import presets
        current = (self.controller.project.synth.mic_array_id
                   if self.controller.is_open else self.array_combo.currentData())
        self.array_combo.blockSignals(True)
        self.array_combo.clear()
        for item in presets():
            self.array_combo.addItem(item["name"], item["id"])
        if self.controller.is_open:
            for item in getattr(self.controller.project, "mic_arrays", []) or []:
                self.array_combo.addItem(item.name, item.id)
        index = self.array_combo.findData(current)
        self.array_combo.setCurrentIndex(max(0, index))
        self.array_combo.blockSignals(False)

    def _array_spec(self):
        from ..synth.arrays import spec_from_project
        if not self.controller.is_open:
            return spec_from_project(None, "tetra4", 1.0)
        return spec_from_project(self.controller.project,
                                 self.array_combo.currentData() or "tetra4",
                                 float(self.spin_scale.value()))

    def edit_array(self):
        if not self.controller.is_open:
            return
        from .array_dialog import ArrayDialog
        dialog = ArrayDialog(self.controller, self.array_combo.currentData(), self)
        dialog.exec() if hasattr(dialog, "exec") else dialog.exec_()
        self._reload_arrays()
        index = self.array_combo.findData(dialog.result_id)
        if index >= 0:
            self.array_combo.setCurrentIndex(index)
        self._on_param_changed()

    def _cfg(self):
        return {
            "sample_rate": self._rate_value(),
            "ir_duration": float(self.spin_ir.value()),
            "mic_radius": 0.05,
            "mic_array": self._array_spec(),
            "motion_segments": int(self.spin_segments.value()),
            "gain_db": float(self.spin_gain.value()),
            "engine_params": self._engine_params(),
        }

    def _scenes(self, limit=None):
        scenes = (self.controller.project.plan or {}).get("scenes", []) \
            if self.controller.is_open else []
        return scenes if limit is None else scenes[:limit]

    def _update_buttons(self):
        running = self.worker is not None and self.worker.isRunning()
        testing = self.test_worker is not None and self.test_worker.isRunning()
        opened = self.controller.is_open
        for btn in (self.btn_render_some, self.btn_render_all, self.btn_render_every):
            btn.setEnabled(opened and not running)
        self.btn_test.setEnabled(not testing)
        self.btn_cancel.setEnabled(running)
        if not running and not testing:
            if not opened:
                self.progress_label.setText("Проект не открыт.")
            elif not self._scenes():
                self.progress_label.setText("Плана нет — соберите его во вкладке «Выборка».")

    # ---------- рендер ----------

    def start(self, limit=None, engine_id=None):
        if self.worker is not None and self.worker.isRunning():
            return
        scenes = self._scenes(limit)
        if not scenes:
            self.progress_label.setText("Сцен нет — сначала соберите план.")
            return
        ident = engine_id or self.engine_combo.currentData()
        engine = _engine_by_id(ident)
        if engine is None or not engine.available():
            reason = getattr(engine, "reason", "") or "движок не найден"
            self.log_view.appendPlainText("{}: недоступен — {}".format(ident, reason))
            self.progress_label.setText("Движок недоступен: " + reason)
            self._engine_queue = []
            return
        self.job_table.setRowCount(len(scenes))
        for row, scene in enumerate(scenes):
            for col, value in enumerate((scene["id"], "в очереди", ident)):
                item = QtWidgets.QTableWidgetItem(value)
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                self.job_table.setItem(row, col, item)
        self.progress_bar.setRange(0, len(scenes))
        self.progress_bar.setValue(0)
        self.progress_label.setText("{}: старт, сцен {}".format(ident, len(scenes)))
        self.worker = RenderWorker(self.controller, ident, self._cfg(), scenes, parent=self)
        self.worker.progress.connect(self._on_progress)
        self.worker.log.connect(lambda text: self.log_view.appendPlainText(text))
        self.worker.done_all.connect(self._on_done)
        self.worker.start()
        self._update_buttons()

    def render_every_engine(self):
        from ..synth import registry
        idents = [e.id for e in registry.engines() if e.available()]
        if not idents:
            self.progress_label.setText("Нет доступных движков.")
            return
        self._engine_queue = idents[1:]
        self.log_view.clear()
        self.log_view.appendPlainText("Сравнительный рендер: " + ", ".join(idents))
        self.start(limit=self.spin_count.value(), engine_id=idents[0])

    def test_engines(self):
        if self.test_worker is not None and self.test_worker.isRunning():
            return
        self.log_view.clear()
        self.log_view.appendPlainText("Проверка движков…")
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
            self.job_table.setItem(index, 1, QtWidgets.QTableWidgetItem(
                text.split(": ", 1)[-1]))

    def _on_done(self, results):
        from ..synth.render import rebuild_index
        self.progress_bar.setValue(self.progress_bar.maximum())
        summary = "{}: готово {}, ошибок {}".format(
            results.get("engine", ""), results["ok"], len(results["errors"]))
        self.progress_label.setText(summary)
        self.log_view.appendPlainText(summary)
        self.worker = None
        try:
            rebuild_index(self.controller, 0.05, self._array_spec())
        except Exception as exc:
            self.log_view.appendPlainText("Индекс не пересобран: {}".format(exc))
        self._reload_compare()
        if self._engine_queue:
            next_id = self._engine_queue.pop(0)
            self.start(limit=self.spin_count.value(), engine_id=next_id)
            return
        self._update_buttons()
        self.changed_callback()

    def cancel(self):
        self._engine_queue = []
        if self.worker is not None and self.worker.isRunning():
            self.worker.request_cancel()

    def open_folder(self):
        from ..synth.render import renders_dir
        if not self.controller.is_open:
            return
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(renders_dir(self.controller))))

    # ---------- сравнение ----------

    def _rendered_engines(self, scene_id):
        from ..synth.render import renders_dir
        if not self.controller.is_open or not scene_id:
            return []
        base = renders_dir(self.controller)
        out = []
        for folder in sorted(p for p in base.iterdir() if p.is_dir()):
            if (folder / (scene_id + "_mic1.wav")).is_file():
                out.append(folder.name)
        return out

    def _reload_compare(self):
        from ..synth.render import renders_dir
        current = self.compare_scene.currentData()
        self.compare_scene.blockSignals(True)
        self.compare_scene.clear()
        if self.controller.is_open:
            base = renders_dir(self.controller)
            found = set()
            for folder in base.iterdir():
                if folder.is_dir():
                    for wav in folder.glob("*_mic1.wav"):
                        found.add(wav.name[:-len("_mic1.wav")])
            for ident in sorted(found):
                self.compare_scene.addItem(ident, ident)
        index = self.compare_scene.findData(current)
        if index >= 0:
            self.compare_scene.setCurrentIndex(index)
        self.compare_scene.blockSignals(False)
        self._reload_compare_buttons()

    def _reload_compare_buttons(self):
        for button in self._compare_buttons:
            self.compare_row.removeWidget(button)
            button.deleteLater()
        self._compare_buttons = []
        scene_id = self.compare_scene.currentData()
        engines = self._rendered_engines(scene_id)
        for ident in engines:
            button = QtWidgets.QPushButton(ident)
            button.clicked.connect(lambda checked=False, e=ident: self._play_compare(e))
            self.compare_row.addWidget(button)
            self._compare_buttons.append(button)
        self.compare_row.addStretch(1)
        self.compare_hint.setText(
            "Готовых движков для сцены: {}".format(len(engines)) if engines
            else "Нет рендеров — нажмите «Рендерить всеми движками».")

    def _play_compare(self, engine_id):
        from ..synth.render import renders_dir
        scene_id = self.compare_scene.currentData()
        if not scene_id:
            return
        path = renders_dir(self.controller, engine_id) / (scene_id + "_mic1.wav")
        if not path.is_file():
            return
        player = getattr(self.window(), "player", None)
        if player is None:
            return
        player.play(path, start=float(self.compare_pos.value()))
        self.progress_label.setText("{} · {} с {:.2f}".format(
            scene_id, engine_id, self.compare_pos.value()))

    def _compare_stop(self):
        player = getattr(self.window(), "player", None)
        if player is not None:
            player.stop()

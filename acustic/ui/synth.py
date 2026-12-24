# -*- coding: utf-8 -*-
"""Вкладка «Синтез»: план, параметры движка, рендер, сравнение движков."""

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


def _render_wav_path(controller, engine_id, scene):
    from ..synth.render import renders_dir, exports_dir
    splits = ("train", "val", "test")
    split = scene.get("split", "")
    base = exports_dir(controller) / "renders" / str(engine_id)
    candidates = []
    if split in splits:
        candidates.append(base / split / (scene["id"] + ".wav"))
    candidates.append(base / (scene["id"] + ".wav"))
    for path in candidates:
        if path.is_file():
            return path
    return candidates[0]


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
            "mic_anchor": [2.5, 2.0, 1.4],
            "sources": [{
                "representative_id": rep.id, "class_id": rep.class_id,
                "recording_id": rec.id, "onset": 0.2,
                "offset": round(0.2 + (offset - mark.onset), 3),
                "clip_onset": mark.onset, "gain_db": 0.0, "snr_db": 20.0,
                "path": [[2.5, 2.0, 1.4]], "position": [2.5, 2.0, 1.4],
                "motion": "static",
                "doa": {"azimuth": 0.0, "elevation": 0.0, "distance": 1.0},
                "split": "train"}],
            "duration": 2.0, "seed": 1, "snr": 20.0,
        }
    return None


class RenderWorker(QtCore.QThread):
    progress = Signal(int, int, str, bool)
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
        from ..synth.arrays import spec_from_project

        results = {"ok": 0, "errors": [], "engine": self._engine_id,
                   "completed": [], "cancelled": False}
        try:
            engine = _engine_by_id(self._engine_id)
            names = {r.id: r.name for r in self._controller.project.representatives}
            total = len(self._scenes)
            for index, scene in enumerate(self._scenes):
                if self._cancel:
                    results["cancelled"] = True
                    self.log.emit("Остановлено пользователем")
                    break
                self.progress.emit(index, total,
                                   "{}: сцена {} из {}".format(self._engine_id, index + 1, total),
                                   False)
                try:
                    if engine is None or not engine.available():
                        raise RuntimeError(getattr(engine, "reason", "") or
                                           "движок {} недоступен".format(self._engine_id))
                    result = SceneRenderer(self._controller, engine, self._cfg).render(scene)
                    split = scene.get("split", "train")
                    out = renders_dir(self._controller, self._engine_id, split)
                    wav = out / (scene["id"] + ".wav")
                    events = out / (scene["id"] + ".csv")
                    write_wav(wav, result["channels"], result["sample_rate"])
                    from ..synth.render import array_setup
                    mics, anchor, _spec = array_setup(scene, self._cfg)
                    write_events_csv(events, scene, self._cfg.get("time_step"),
                                     result["sample_rate"], names, anchor)
                    # превью _mic1 больше не создаётся; чистим возможный старый файл
                    for stale in (out / (scene["id"] + "_mic1.wav"),
                                  renders_dir(self._controller, self._engine_id)
                                  / (scene["id"] + "_mic1.wav")):
                        try:
                            if stale.is_file():
                                stale.unlink()
                        except OSError:
                            pass
                except Exception as exc:
                    results["errors"].append("{}: {}".format(scene.get("id", "?"), exc))
                    self.log.emit("{}: ошибка: {}".format(scene.get("id", "?"), exc))
                    self.progress.emit(index, total, "✗ ошибка", False)
                    continue
                results["ok"] += 1
                results["completed"].append(scene.get("id", ""))
                self.progress.emit(index, total, "✓", True)
        finally:
            self.done_all.emit(results)


class EngineTestWorker(QtCore.QThread):
    log = Signal(str)
    done = Signal(str)

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._controller = controller
        self._cancel = False

    def request_cancel(self):
        self._cancel = True

    def run(self):
        from ..synth import registry
        from ..synth.render import SceneRenderer
        ok_count = total = 0
        summary = "Проверка не выполнена"
        try:
            scene = None
            try:
                scene = _test_scene(self._controller) if self._controller.is_open else None
            except Exception as exc:
                self.log.emit("Тестовая сцена не собрана: {}".format(exc))
            cfg = {"sample_rate": 8000, "ir_duration": 0.3, "mic_radius": 0.05,
                   "motion_segments": 1, "gain_db": -6.0, "engine_params": {"max_order": 4}}
            for engine in registry.engines():
                if self._cancel:
                    self.log.emit("Проверка остановлена пользователем")
                    break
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
                    self.log.emit("{}: доступен, рендер пропущен (нужен проект с разметкой)".format(ident))
                    continue
                started = time.perf_counter()
                try:
                    SceneRenderer(self._controller, engine, cfg).render(scene)
                    ok_count += 1
                    self.log.emit("{}: тестовый рендер за {:.2f} с".format(
                        ident, time.perf_counter() - started))
                except Exception as exc:
                    self.log.emit("{}: доступен, но рендер не смог — {}".format(ident, exc))
            summary = "Движков: {}, работают: {}".format(total, ok_count)
        finally:
            self.done.emit(summary)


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
        self._plan_rows = []
        self._build_ui()
        self.refresh()

    def _notify_lock(self, locked):
        window = self.window()
        if window is not None and hasattr(window, "set_busy_lock"):
            window.set_busy_lock(locked)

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
        self._row(lay, "Длина импульса, с:", self.spin_ir)

        self.spin_time_step = QtWidgets.QDoubleSpinBox()
        self.spin_time_step.setRange(0.005, 1.0)
        self.spin_time_step.setDecimals(3)
        self.spin_time_step.setSingleStep(0.01)
        self.spin_time_step.setSuffix(" с")
        self._row(lay, "Шаг событий (CSV), с:", self.spin_time_step)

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
        self.btn_render_every = QtWidgets.QPushButton("Рендерить первые N сцен всеми движками")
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

        self.plan_table = QtWidgets.QTableWidget()
        self.plan_table.setColumnCount(10)
        self.plan_table.setHorizontalHeaderLabels(
            ["✓", "Пример", "Смесь групп", "Часть", "Комната, м", "Эхо, с",
             "Движение", "Звуков", "SNR, дБ", "Новые условия"])
        self.plan_table.horizontalHeader().setStretchLastSection(True)
        self.plan_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        right.addWidget(self.plan_table, 1)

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
        self.log_view.setMaximumHeight(130)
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
        if self.rate_combo.lineEdit() is not None:
            self.rate_combo.lineEdit().editingFinished.connect(self._on_param_changed)
        for spin in (self.spin_ir, self.spin_time_step, self.spin_segments, self.spin_gain):
            spin.valueChanged.connect(self._on_param_changed)
        self.plan_table.itemDoubleClicked.connect(self._on_plan_double_click)

    # ---------- параметры ----------

    def refresh(self):
        self._loading = True
        try:
            self._load_controls()
            self._reload_arrays()
            self._reload_engines()
            self._reload_params()
            self._reload_plan_table()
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
        self.spin_time_step.setValue(float(getattr(spec, "time_step", 0.05)))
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
            if ident == current:
                chosen = ident
        if chosen is None:
            for engine in registry.engines():
                if engine.available():
                    chosen = engine.id
                    break
        if chosen:
            self.engine_combo.setCurrentIndex(max(0, self.engine_combo.findData(chosen)))
        self.engine_combo.blockSignals(False)

    def _stored_params(self, ident):
        if not self.controller.is_open:
            return {}
        store = getattr(self.controller.project.synth, "per_engine", None)
        if not isinstance(store, dict):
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

    def _engine_params_for(self, ident):
        if not ident:
            return {}
        if ident == self.engine_combo.currentData():
            return self._engine_params()
        engine = _engine_by_id(ident)
        schema = engine.params_schema() if engine is not None else []
        stored = self._stored_params(ident)
        out = {}
        for item in schema:
            key = item.get("key")
            if key is not None:
                out[key] = stored.get(key, item.get("default"))
        return out

    def _engine_params(self):
        out = {}
        for key, widget in self._param_widgets.items():
            out[key] = bool(widget.isChecked()) if isinstance(widget, QtWidgets.QCheckBox) \
                else widget.value()
        return out

    def _on_engine_changed(self, *_):
        self._reload_params()
        self._on_param_changed()
        self._reload_plan_table()
        self._update_buttons()

    def _on_param_changed(self, *_):
        if self._loading or not self.controller.is_open:
            return
        spec = self.controller.project.synth
        ident = self.engine_combo.currentData()
        if ident:
            spec.engine = ident
        spec.sample_rate = self._rate_value()
        spec.ir_duration = float(self.spin_ir.value())
        spec.time_step = float(self.spin_time_step.value())
        spec.mic_array_id = self.array_combo.currentData() or "tetra4"
        spec.mic_scale = float(self.spin_scale.value())
        spec.mic_radius = 0.05 * float(self.spin_scale.value())
        spec.motion_segments = int(self.spin_segments.value())
        spec.gain_db = float(self.spin_gain.value())
        if not isinstance(getattr(spec, "per_engine", None), dict):
            spec.per_engine = {}
        if ident:
            spec.per_engine[ident] = self._engine_params()
        self.controller.touch(clear_plan=False)

    def _rate_value(self):
        text = self.rate_combo.currentText().strip().replace(" ", "")
        try:
            value = int(text)
        except ValueError:
            try:
                value = int(self.rate_combo.currentData() or 16000)
            except (TypeError, ValueError):
                value = 16000
        return max(1000, min(384000, value))

    def _cfg(self, engine_id=None):
        ident = engine_id or self.engine_combo.currentData()
        return {
            "sample_rate": self._rate_value(),
            "ir_duration": float(self.spin_ir.value()),
            "time_step": float(self.spin_time_step.value()),
            "mic_radius": 0.05,
            "mic_array": self._array_spec(),
            "motion_segments": int(self.spin_segments.value()),
            "gain_db": float(self.spin_gain.value()),
            "engine_params": self._engine_params_for(ident),
        }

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

    # ---------- план и статусы ----------

    def _scenes(self, limit=None):
        scenes = (self.controller.project.plan or {}).get("scenes", []) \
            if self.controller.is_open else []
        return scenes if limit is None else scenes[:limit]

    def _reload_plan_table(self):
        self.plan_table.setRowCount(0)
        self._plan_rows = []
        if not self.controller.is_open:
            return
        project = self.controller.project
        scenes = self._scenes()
        self._plan_rows = list(scenes[:5000])
        names = {"train": "обучение", "val": "проверка", "test": "экзамен"}
        engine_id = self.engine_combo.currentData()
        split_names = {"train": "обучение", "val": "проверка", "test": "экзамен"}
        self.plan_table.setRowCount(len(self._plan_rows))
        for row, scene in enumerate(self._plan_rows):
            done = bool(engine_id and _render_wav_path(self.controller, engine_id, scene).is_file())
            status = QtWidgets.QTableWidgetItem("✓" if done else "")
            status.setTextAlignment(Qt.AlignCenter)
            if done:
                status.setForeground(QtGui.QBrush(QtGui.QColor("#1a9850")))
                font = status.font()
                font.setBold(True)
                status.setFont(font)
            status.setFlags(status.flags() & ~Qt.ItemIsEditable)
            self.plan_table.setItem(row, 0, status)
            values = [scene["id"],
                      scene.get("scenario_label") or " + ".join(
                          (project.find_class(c).name if project.find_class(c) else str(c))
                          for c in scene.get("classes", [])),
                      names.get(scene.get("split", "train"), scene.get("split", "")),
                      "{:.1f} x {:.1f} x {:.1f}".format(*scene["room"]["dims"]),
                      "{:.2f}".format(scene["room"].get("t60", 0.0)),
                      {"static": "стоячее", "linear": "прямолинейное",
                       "curved": "криволинейное"}.get(scene["room"].get("motion"),
                                                      scene["room"].get("motion", "")),
                      str(len(scene["sources"])),
                      "{:.1f}".format(float(scene.get("snr", 0.0))),
                      "да" if scene["room"].get("held_out") else "нет"]
            for offset, value in enumerate(values, start=1):
                item = QtWidgets.QTableWidgetItem(value)
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                if offset == 1:
                    item.setData(Qt.UserRole, scene["id"])
                self.plan_table.setItem(row, offset, item)
        self.plan_table.resizeColumnsToContents()
        self.plan_table.setColumnWidth(0, 30)

    def _set_status(self, row, text, color=None):
        if row < 0 or row >= self.plan_table.rowCount():
            return
        item = self.plan_table.item(row, 0)
        if item is None:
            item = QtWidgets.QTableWidgetItem()
            item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            self.plan_table.setItem(row, 0, item)
        item.setText(text)
        item.setTextAlignment(Qt.AlignCenter)
        if color:
            item.setForeground(QtGui.QBrush(QtGui.QColor(color)))
        else:
            item.setForeground(QtGui.QBrush(QtGui.QColor("#c0392b")))

    def _on_plan_double_click(self, item):
        row = item.row()
        if row < 0 or row >= len(self._plan_rows):
            return
        scene = self._plan_rows[row]
        names = {"train": "обучение", "val": "проверка", "test": "экзамен"}
        lines = [
            "Пример: {}   часть: {}".format(scene["id"], names.get(scene.get("split"), "")),
            "Смесь: {}".format(scene.get("scenario_label", "")),
            "Комната: {} м, эхо {:.2f} с".format(
                " x ".join("{:.2f}".format(v) for v in scene["room"]["dims"]),
                scene["room"].get("t60", 0.0)),
            "Массив микрофонов: {}".format(scene.get("mic_anchor", "центр")),
            "Поглощение [x0,x1,y0,y1,пол,потолок]: {}".format(
                scene["room"].get("abs6", [])),
            "Движение: {}   SNR сцены: {:.0f} дБ".format(
                scene["room"]["motion"], scene.get("snr", 0.0)),
            "", "Звуки:",
        ]
        for source in scene["sources"]:
            rep = self.controller.project.find_representative(source["representative_id"])
            lines.append("  {}  {:.2f} → {:.2f} с  азимут {:.0f}°  угол {:.0f}°  "
                         "{:.2f} м  SNR {:.0f} дБ".format(
                             rep.name if rep else source["representative_id"],
                             source["onset"], source["offset"], source["doa"]["azimuth"],
                             source["doa"]["elevation"], source["doa"]["distance"],
                             float(source.get("snr_db", scene.get("snr", 0.0)))))
        view = QtWidgets.QPlainTextEdit()
        view.setReadOnly(True)
        view.setPlainText("\n".join(lines))
        view.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("Пример " + scene["id"])
        dialog.resize(840, 440)
        layout = QtWidgets.QVBoxLayout(dialog)
        layout.addWidget(view)
        dialog.exec() if hasattr(dialog, "exec") else dialog.exec_()

    def _update_buttons(self):
        running = self.worker is not None and self.worker.isRunning()
        testing = self.test_worker is not None and self.test_worker.isRunning()
        opened = self.controller.is_open
        has_plan = bool((self.controller.project.plan or {}).get("scenes")) if opened else False
        for btn in (self.btn_render_some, self.btn_render_all, self.btn_render_every):
            btn.setEnabled(opened and has_plan and not running)
        self.btn_test.setEnabled(not testing and not running)
        self.btn_cancel.setEnabled(running or testing)
        busy = running or testing
        for widget in (self.engine_combo, self.rate_combo, self.spin_ir, self.spin_time_step,
                       self.array_combo, self.spin_scale, self.btn_array, self.spin_segments,
                       self.spin_gain, self.params_box, self.spin_count, self.btn_test):
            widget.setEnabled(opened and not busy)
        if not running and not testing:
            if not opened:
                self.progress_label.setText("Проект не открыт.")
            elif not has_plan:
                self.progress_label.setText("План не собран — сначала соберите его во вкладке «Выборка».")
            elif self.progress_label.text() in ("Заданий нет", "План не собран — сначала соберите его во вкладке «Выборка»."):
                self.progress_label.setText("План готов: сцен {}.".format(len(self._scenes())))

    # ---------- рендер ----------

    def start(self, limit=None, engine_id=None):
        if self.worker is not None and self.worker.isRunning():
            return
        scenes = self._scenes(limit)
        if not scenes:
            self.progress_label.setText("Сцен нет — сначала соберите план во вкладке «Выборка».")
            return
        ident = engine_id or self.engine_combo.currentData()
        engine = _engine_by_id(ident)
        if engine is None or not engine.available():
            reason = getattr(engine, "reason", "") or "движок не найден"
            self.log_view.appendPlainText("{}: недоступен — {}".format(ident, reason))
            self.progress_label.setText("Движок недоступен: " + reason)
            self._engine_queue = []
            return
        self.progress_bar.setRange(0, len(scenes))
        self.progress_bar.setValue(0)
        self.progress_label.setText("{}: старт, сцен {}".format(ident, len(scenes)))
        self.worker = RenderWorker(self.controller, ident, self._cfg(ident), scenes, parent=self)
        self.worker.progress.connect(self._on_progress)
        self.worker.log.connect(lambda text: self.log_view.appendPlainText(text))
        self.worker.done_all.connect(self._on_done)
        self.worker.start()
        self._update_buttons()
        self._notify_lock(True)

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
        self._notify_lock(True)

    def _on_test_done(self, summary):
        self.test_worker = None
        self.log_view.appendPlainText(summary)
        self.progress_label.setText(summary)
        self._update_buttons()
        self._notify_lock(False)

    def _on_progress(self, index, total, text, ok):
        self.progress_bar.setValue(index + (1 if ok else 0))
        self.progress_label.setText("{}: {}/{}".format(text, min(index + 1, total), total))
        if ok:
            self._set_status(index, "✓", "#1a9850")
        elif text.startswith("✗"):
            self._set_status(index, "✗", "#c0392b")
        else:
            self._set_status(index, "…", "#8a6d00")

    def _on_done(self, results):
        from ..synth.render import rebuild_index
        self.worker = None
        cancelled = bool(results.get("cancelled"))
        if not cancelled:
            self.progress_bar.setValue(self.progress_bar.maximum())
        summary = "{}: готово {}, ошибок {}{}".format(
            results.get("engine", ""), results["ok"], len(results["errors"]),
            ", остановлено" if cancelled else "")
        self.progress_label.setText(summary)
        self.log_view.appendPlainText(summary)
        try:
            rebuild_index(self.controller, 0.05, self._array_spec())
        except Exception as exc:
            self.log_view.appendPlainText("Индекс не пересобран: {}".format(exc))
        self._reload_plan_table()
        self._reload_compare()
        if self._engine_queue and not cancelled:
            next_id = self._engine_queue.pop(0)
            self.start(limit=self.spin_count.value(), engine_id=next_id)
            return
        self._engine_queue = []
        self._update_buttons()
        self._notify_lock(False)
        self.changed_callback()

    def cancel(self):
        self._engine_queue = []
        if self.worker is not None and self.worker.isRunning():
            self.worker.request_cancel()
        if self.test_worker is not None and self.test_worker.isRunning():
            self.test_worker.request_cancel()

    def open_folder(self):
        from ..synth.render import renders_dir
        if not self.controller.is_open:
            return
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(renders_dir(self.controller))))

    # ---------- сравнение ----------

    def _rendered_engines(self, scene_id):
        from ..synth.render import exports_dir
        if not self.controller.is_open or not scene_id:
            return []
        base = exports_dir(self.controller) / "renders"
        if not base.is_dir():
            return []
        out = []
        for folder in sorted(p for p in base.iterdir() if p.is_dir()):
            if any(folder.rglob(scene_id + ".wav")):
                out.append(folder.name)
        return out

    def _reload_compare(self):
        from ..synth.render import exports_dir
        current = self.compare_scene.currentData()
        self.compare_scene.blockSignals(True)
        self.compare_scene.clear()
        if self.controller.is_open:
            base = exports_dir(self.controller) / "renders"
            found = set()
            if base.is_dir():
                for folder in base.iterdir():
                    if folder.is_dir():
                        for wav in folder.rglob("*.wav"):
                            if wav.name.endswith("_mic1.wav"):
                                continue
                            found.add(wav.stem)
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
            else "Нет рендеров — нажмите «Рендерить … всеми движками».")

    def _compare_path(self, engine_id, scene_id):
        from ..synth.render import exports_dir
        base = exports_dir(self.controller) / "renders" / str(engine_id)
        if not base.is_dir():
            return None
        for split in ("train", "val", "test", ""):
            folder = base / split if split else base
            candidate = folder / (scene_id + ".wav")
            if candidate.is_file():
                return candidate
        for path in sorted(base.rglob(scene_id + ".wav")):
            if not path.name.endswith("_mic1.wav"):
                return path
        return None

    def _play_compare(self, engine_id):
        scene_id = self.compare_scene.currentData()
        if not scene_id:
            return
        path = self._compare_path(engine_id, scene_id)
        if path is None or not path.is_file():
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

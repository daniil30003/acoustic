# -*- coding: utf-8 -*-
"""Вкладка «Выборка»: комнаты, источник, фон, разбиение, смеси групп."""

import uuid

from ..qt import QtWidgets, QtGui, Qt, QtCore, Signal, exec_dialog
from ..model.schema import Scenario, MOTION_KINDS, normalize_motion
from ..sampling.plan import (build_plan, build_rooms, max_instances_for_budget,
                             max_per_class_for_scenes, usable_representatives,
                             scenario_label, scenario_combos_count)
from ..sampling.coverage import coverage_text

MOTIONS = [("static", "Стоячее"), ("linear", "Прямолинейное"), ("curved", "Криволинейное")]
SPLIT_COLORS = {"train": "accent", "val": "warning", "test": "success"}


def _exec(menu):
    menu.exec(QtGui.QCursor.pos()) if hasattr(menu, "exec") else menu.exec_(QtGui.QCursor.pos())


class SplitBar(QtWidgets.QWidget):
    """Полоса долей обучения / проверки / экзамена с перетаскиваемыми границами."""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._train, self._val, self._test = 0.7, 0.15, 0.15
        self._drag = None
        self.setMinimumWidth(240)
        self.setFixedHeight(44)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)

    def set_values(self, train, val, test):
        """Каскад: обучение и проверка независимы, экзамен — остаток."""
        train = min(1.0, max(0.0, float(train)))
        val = min(1.0, max(0.0, float(val)))
        val = min(val, max(0.0, 1.0 - train))
        self._train, self._val = train, val
        self._test = max(0.0, 1.0 - train - val)
        self.update()

    def set_share(self, key, value):
        """Каскад: предыдущие части не двигаются, забирает только экзамен."""
        value = min(1.0, max(0.0, float(value)))
        if key == "test":
            return
        if key == "train":
            self._train = value
            self._val = min(self._val, max(0.0, 1.0 - value))
        else:
            self._val = min(value, max(0.0, 1.0 - self._train))
        self._test = max(0.0, 1.0 - self._train - self._val)
        self.update()
        self.changed.emit()

    def values(self):
        return {"train": self._train, "val": self._val, "test": self._test}

    def set_val_enabled(self, on):
        if on and self._val <= 0.001 and self._test > 0.001:
            half = self._test / 2.0
            self._val, self._test = half, self._test - half
        elif not on and self._val > 0.0:
            self._test += self._val
            self._val = 0.0
        self.update()
        self.changed.emit()

    def val_enabled(self):
        return self._val > 0.001

    def _x(self, fraction):
        return int(fraction * max(1, self.width() - 1))

    def _frac(self, x):
        return min(1.0, max(0.0, x / float(max(1, self.width() - 1))))

    def _handles(self):
        out = [("train", self._train)]
        if self._val > 0.001:
            out.append(("val", self._train + self._val))
        return out

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        x = event.position().x() if hasattr(event, "position") else event.pos().x()
        best, dist = None, 1e9
        for name, value in self._handles():
            d = abs(self._x(value) - x)
            if d < dist:
                best, dist = name, d
        self._drag = best

    def mouseMoveEvent(self, event):
        if self._drag is None:
            return
        x = event.position().x() if hasattr(event, "position") else event.pos().x()
        f = self._frac(x)
        if self._drag == "train":
            train = min(1.0, max(0.0, f))
            self._train = train
            self._val = min(self._val, max(0.0, 1.0 - train))
        else:
            boundary = min(1.0, max(self._train, f))
            self._val = max(0.0, boundary - self._train)
        self._test = max(0.0, 1.0 - self._train - self._val)
        self.update()
        self.changed.emit()

    def mouseReleaseEvent(self, event):
        self._drag = None

    def paintEvent(self, event):
        from . import theme
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
        top, height = 4, 20
        width = self.width() - 1
        spans = [("Обучение", self._train, "accent"),
                 ("Проверка", self._val, "warning"),
                 ("Экзамен", self._test, "success")]
        x = 0.0
        for label, value, key in spans:
            if value <= 0.0005:
                continue
            w = value * width
            rect = QtCore.QRectF(x, top, w, height)
            color = QtGui.QColor(theme.C[key])
            color.setAlpha(190)
            painter.setPen(Qt.NoPen)
            painter.setBrush(color)
            painter.drawRoundedRect(rect, 4, 4)
            painter.setPen(QtGui.QColor(theme.on_color(color.name())))
            text = "{} {:.0f}%".format(label, value * 100)
            metrics = QtGui.QFontMetrics(painter.font())
            painter.drawText(rect, Qt.AlignCenter,
                             metrics.elidedText(text, Qt.ElideRight, max(0, int(w) - 6)))
            x += w
        painter.setBrush(QtGui.QColor(theme.C["surface"]))
        painter.setPen(QtGui.QPen(QtGui.QColor(theme.C["border_strong"]), 2))
        for _name, value in self._handles():
            hx = self._x(value)
            painter.drawRoundedRect(QtCore.QRectF(hx - 4, top - 3, 8, height + 6), 3, 3)
        painter.end()


class ScenarioDialog(QtWidgets.QDialog):
    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.project = project
        self.setWindowTitle("Новая смесь групп")
        self.resize(440, 240)
        layout = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        entries = [("Группа: " + c.name, c.id) for c in project.classes]
        self.combos = []
        allow_triples = bool(getattr(project.sampling, "allow_triples", False))
        max_poly = max(1, min(int(getattr(project.sampling, "max_polyphony", 2) or 2),
                              3 if allow_triples else 2))
        self.max_poly = max_poly
        labels = ("Первая группа:", "Вторая группа:", "Третья группа:")
        for index, title in enumerate(labels):
            combo = QtWidgets.QComboBox()
            if index:
                combo.addItem("(не нужна)", "")
            for label, ident in entries:
                combo.addItem(label, ident)
            form.addRow(title, combo)
            self.combos.append(combo)
        if not entries:
            hint = QtWidgets.QLabel("Сначала создайте группы в разделе «Классы».")
            hint.setWordWrap(True)
            layout.addWidget(hint)
        self.mass_spin = QtWidgets.QDoubleSpinBox()
        self.mass_spin.setRange(0.0, 10.0)
        self.mass_spin.setDecimals(1)
        self.mass_spin.setValue(2.0)
        form.addRow("Вес (как часто):", self.mass_spin)
        self.overlap_spin = QtWidgets.QSpinBox()
        self.overlap_spin.setRange(0, 100)
        self.overlap_spin.setValue(50)
        self.overlap_spin.setSuffix(" %")
        self.overlap_label = QtWidgets.QLabel("Наложение:")
        form.addRow(self.overlap_label, self.overlap_spin)
        layout.addLayout(form)
        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        for index, combo in enumerate(self.combos):
            combo.currentIndexChanged.connect(self._sync_overlap)
            combo.setEnabled(index < max_poly)
        self._sync_overlap()

    def _chosen(self):
        out = []
        for combo in self.combos:
            value = combo.currentData()
            if value and value not in out:
                out.append(value)
        return out

    def _sync_overlap(self, *_):
        many = len(self._chosen()) >= 2
        self.overlap_spin.setEnabled(many)
        self.overlap_label.setEnabled(many)

    def _validate(self):
        chosen = self._chosen()
        if not chosen:
            QtWidgets.QMessageBox.warning(self, "Ошибка", "Выберите хотя бы одну группу")
            return
        if len(chosen) > self.max_poly:
            QtWidgets.QMessageBox.warning(
                self, "Ошибка",
                "В смеси может быть не больше {} групп(ы).".format(self.max_poly))
            return
        self.accept()

    def values(self):
        chosen = self._chosen()
        return {"classes": chosen, "mass": float(self.mass_spin.value()),
                "overlap": (self.overlap_spin.value() / 100.0) if len(chosen) >= 2 else 0.0}


class SamplingTab(QtWidgets.QWidget):
    def __init__(self, controller, changed_callback, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.changed_callback = changed_callback
        self._loading = False
        self._syncing_split = False
        self._build_ui()
        self.refresh()

    def _int(self, low, high, step):
        spin = QtWidgets.QSpinBox()
        spin.setMinimumWidth(76)
        spin.setRange(low, high)
        spin.setSingleStep(step)
        return spin

    def _float(self, low, high, step, decimals):
        spin = QtWidgets.QDoubleSpinBox()
        spin.setMinimumWidth(76)
        spin.setRange(low, high)
        spin.setSingleStep(step)
        spin.setDecimals(decimals)
        return spin

    def _pair(self, a, b):
        box = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(a)
        layout.addWidget(b)
        return box

    def _percent(self, low, high):
        spin = QtWidgets.QSpinBox()
        spin.setMinimumWidth(76)
        spin.setRange(low, high)
        spin.setSuffix(" %")
        return spin

    def _build_ui(self):
        root = QtWidgets.QHBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        splitter = QtWidgets.QSplitter(Qt.Horizontal)
        splitter.setChildrenCollapsible(False)
        root.addWidget(splitter, 1)

        left = QtWidgets.QScrollArea()
        left.setWidgetResizable(True)
        left.setFrameShape(QtWidgets.QFrame.NoFrame)
        left.setMinimumWidth(360)
        left.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        panel = QtWidgets.QWidget()
        form = QtWidgets.QVBoxLayout(panel)
        form.setContentsMargins(8, 8, 12, 8)
        form.setSpacing(7)

        def group(title):
            box = QtWidgets.QGroupBox(title)
            layout = QtWidgets.QFormLayout(box)
            layout.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            form.addWidget(box)
            return layout

        plan = group("План")
        self.spin_budget = self._int(20, 20000, 10)
        self.spin_seed = self._int(1, 999999, 1)
        self.spin_duration = self._float(0.5, 60.0, 0.5, 1)
        self.spin_fill = self._percent(10, 100)
        plan.addRow("Примеров:", self.spin_budget)
        plan.addRow("Seed:", self.spin_seed)
        plan.addRow("Длительность сцены, с:", self.spin_duration)
        plan.addRow("Занятость сцены:", self.spin_fill)

        rooms = group("Комнаты")
        self.spin_rooms = self._int(1, 400, 1)
        self.rooms_hint = QtWidgets.QLabel("")
        self.rooms_hint.setProperty("role", "muted")
        self.spin_x0 = self._float(2.5, 30.0, 0.5, 1)
        self.spin_x1 = self._float(2.5, 40.0, 0.5, 1)
        self.spin_y0 = self._float(2.0, 30.0, 0.5, 1)
        self.spin_y1 = self._float(2.0, 40.0, 0.5, 1)
        self.spin_z0 = self._float(2.2, 12.0, 0.1, 1)
        self.spin_z1 = self._float(2.2, 15.0, 0.1, 1)
        self.spin_w0 = self._percent(2, 98)
        self.spin_w1 = self._percent(2, 98)
        self.spin_f0 = self._percent(2, 98)
        self.spin_f1 = self._percent(2, 98)
        self.spin_c0 = self._percent(2, 98)
        self.spin_c1 = self._percent(2, 98)
        rooms.addRow("Разных комнат:", self.spin_rooms)
        rooms.addRow("", self.rooms_hint)
        rooms.addRow("Ширина комнаты, м:", self._pair(self.spin_x0, self.spin_x1))
        rooms.addRow("Глубина комнаты, м:", self._pair(self.spin_y0, self.spin_y1))
        rooms.addRow("Высота комнаты, м:", self._pair(self.spin_z0, self.spin_z1))
        rooms.addRow("Стены отражают:", self._pair(self.spin_w0, self.spin_w1))
        rooms.addRow("Пол отражает:", self._pair(self.spin_f0, self.spin_f1))
        rooms.addRow("Потолок отражает:", self._pair(self.spin_c0, self.spin_c1))

        source = group("Источник относительно микрофонного массива")
        self.spin_d0 = self._float(0.3, 20.0, 0.1, 1)
        self.spin_d1 = self._float(0.3, 30.0, 0.1, 1)
        self.spin_h0 = self._float(-5.0, 5.0, 0.1, 1)
        self.spin_h1 = self._float(-5.0, 5.0, 0.1, 1)
        self.spin_speed = self._float(0.0, 5.0, 0.1, 1)
        self.spin_step = self._float(0.01, 1.0, 0.01, 2)
        source.addRow("Расстояние до массива, м:", self._pair(self.spin_d0, self.spin_d1))
        source.addRow("Высота относительно массива, м:", self._pair(self.spin_h0, self.spin_h1))
        self.motion_checks = {}
        motion_row = QtWidgets.QHBoxLayout()
        for key, label in MOTIONS:
            check = QtWidgets.QCheckBox(label)
            self.motion_checks[key] = check
            check.toggled.connect(self._on_motion_toggled)
            motion_row.addWidget(check)
        box = QtWidgets.QWidget()
        box.setLayout(motion_row)
        source.addRow("Движение:", box)
        source.addRow("Скорость движения, м/с:", self.spin_speed)
        source.addRow("Шаг траектории, с:", self.spin_step)

        noise = group("Фон и сигнал/шум")
        self.spin_s0 = self._float(-20.0, 40.0, 1.0, 0)
        self.spin_s1 = self._float(-20.0, 60.0, 1.0, 0)
        noise.addRow("Сигнал/шум источника, дБ:", self._pair(self.spin_s0, self.spin_s1))

        split = group("Разбиение")
        self.split_bar = SplitBar()
        split.addRow(self.split_bar)
        self.split_spins = {}
        split_row = QtWidgets.QHBoxLayout()
        for key, title in (("train", "Обучение"), ("val", "Проверка"), ("test", "Экзамен")):
            spin = QtWidgets.QSpinBox()
            spin.setRange(0, 100)
            spin.setSuffix(" %")
            spin.setMinimumWidth(82)
            spin.setToolTip(title + ": доля сцен/классов этой части")
            if key == "test":
                spin.setReadOnly(True)
                spin.setToolTip("Экзамен: остаток 100 % − обучение − проверка")
            spin.valueChanged.connect(lambda value, k=key: self._on_split_spin_changed(k, value))
            self.split_spins[key] = spin
            split_row.addWidget(QtWidgets.QLabel(title))
            split_row.addWidget(spin)
        wrap = QtWidgets.QWidget()
        wrap.setLayout(split_row)
        split.addRow("Доли частей:", wrap)
        self.check_exam = QtWidgets.QCheckBox("Экзамен в новых условиях")
        split.addRow(self.check_exam)
        self.spin_exam_rooms = self._percent(5, 50)
        self.spin_exam_sectors = self._percent(5, 50)
        split.addRow("Комнат только для экзамена:", self.spin_exam_rooms)
        split.addRow("Направлений только для экзамена:", self.spin_exam_sectors)

        actions = QtWidgets.QVBoxLayout()
        self.btn_plan = QtWidgets.QPushButton("Собрать план")
        self.btn_clear = QtWidgets.QPushButton("Очистить план")
        actions.addWidget(self.btn_plan)
        actions.addWidget(self.btn_clear)
        form.addLayout(actions)
        form.addStretch(1)
        left.setWidget(panel)
        splitter.addWidget(left)

        right = QtWidgets.QVBoxLayout()
        self.warn_label = QtWidgets.QLabel("")
        self.warn_label.setWordWrap(True)
        self.warn_label.setProperty("role", "warn")
        right.addWidget(self.warn_label)

        self.scenario_table = QtWidgets.QTableWidget()
        self.scenario_table.setColumnCount(6)
        self.scenario_table.setHorizontalHeaderLabels(
            ["Смесь групп", "Вес", "Доля, %", "Наложение, %", "Комбинаций", "Покрыто"])
        self.scenario_table.horizontalHeader().setStretchLastSection(True)
        self.scenario_table.setMinimumHeight(220)
        right.addWidget(self.scenario_table, 1)

        buttons = QtWidgets.QHBoxLayout()
        self.btn_scn_add = QtWidgets.QPushButton("Добавить смесь")
        self.btn_scn_del = QtWidgets.QPushButton("Убрать смесь")
        self.btn_scn_balance = QtWidgets.QPushButton("Выровнять веса")
        self.btn_scn_regen = QtWidgets.QPushButton("Пересобрать из групп")
        for btn in (self.btn_scn_add, self.btn_scn_del, self.btn_scn_balance, self.btn_scn_regen):
            buttons.addWidget(btn)
        self.check_triples = QtWidgets.QCheckBox("Тройные смеси")
        buttons.addWidget(self.check_triples)
        buttons.addStretch(1)
        right.addLayout(buttons)

        self.coverage_view = QtWidgets.QPlainTextEdit()
        self.coverage_view.setReadOnly(True)
        self.coverage_view.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.coverage_view.setMaximumHeight(190)
        right.addWidget(self.coverage_view, 0)

        right_wrap = QtWidgets.QWidget()
        right_wrap.setLayout(right)
        splitter.addWidget(right_wrap)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([500, 500])
        self._splitter = splitter
        self._split_sized = False

        self.btn_plan.clicked.connect(self.build)
        self.btn_clear.clicked.connect(self.clear)
        self.btn_scn_add.clicked.connect(self.add_scenario)
        self.btn_scn_del.clicked.connect(self.delete_scenario)
        self.btn_scn_balance.clicked.connect(self.balance)
        self.btn_scn_regen.clicked.connect(self.regenerate)
        self.split_bar.changed.connect(self._on_split_bar_changed)
        self.check_exam.toggled.connect(self._on_param_changed)
        self.check_triples.toggled.connect(self._on_param_changed)
        for spin in (self.spin_budget, self.spin_seed, self.spin_duration, self.spin_fill,
                     self.spin_rooms, self.spin_x0, self.spin_x1, self.spin_y0, self.spin_y1,
                     self.spin_z0, self.spin_z1, self.spin_w0, self.spin_w1,
                     self.spin_f0, self.spin_f1, self.spin_c0, self.spin_c1,
                     self.spin_d0, self.spin_d1, self.spin_h0, self.spin_h1,
                     self.spin_speed, self.spin_step, self.spin_s0, self.spin_s1,
                     self.spin_exam_rooms, self.spin_exam_sectors):
            spin.valueChanged.connect(self._on_param_changed)
        self._lock_spins()

    def _lock_spins(self):
        for widget in self.findChildren(QtWidgets.QAbstractSpinBox):
            widget.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
            widget.installEventFilter(self)
        for widget in self.findChildren(QtWidgets.QComboBox):
            widget.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QtCore.QEvent.Wheel and isinstance(
                obj, (QtWidgets.QAbstractSpinBox, QtWidgets.QComboBox)):
            event.ignore()
            return True
        return super().eventFilter(obj, event)

    def showEvent(self, event):
        super().showEvent(event)
        if not getattr(self, "_split_sized", False):
            self._split_sized = True
            total = max(700, self.width())
            half = total // 2
            self._splitter.setSizes([half, total - half])

    def refresh(self):
        self._loading = True
        try:
            self._load_controls()
            self._reload_scenarios()
            self._reload_dynamic()
        finally:
            self._loading = False

    def _load_controls(self):
        if not self.controller.is_open:
            return
        sp = self.controller.project.sampling
        room = self.controller.project.room
        self.spin_budget.setValue(int(sp.budget))
        self.spin_seed.setValue(int(sp.seed))
        self.spin_duration.setValue(float(sp.scene_duration))
        self.spin_fill.setValue(int(round(float(getattr(sp, "fill", 0.7)) * 100)))
        legacy = max(1, int(room.bins) ** 2 * len(room.motions or ["static"])
                     * int(room.replicates))
        self.spin_rooms.setValue(int(getattr(room, "rooms_count", 0) or legacy))
        self.spin_x0.setValue(float(room.x_min))
        self.spin_x1.setValue(float(room.x_max))
        self.spin_y0.setValue(float(room.y_min))
        self.spin_y1.setValue(float(room.y_max))
        self.spin_z0.setValue(float(room.z_min))
        self.spin_z1.setValue(float(room.z_max))
        self.spin_w0.setValue(int(round(float(room.reflect_min) * 100)))
        self.spin_w1.setValue(int(round(float(room.reflect_max) * 100)))
        self.spin_f0.setValue(int(round(float(getattr(room, "floor_reflect_min", 0.80)) * 100)))
        self.spin_f1.setValue(int(round(float(getattr(room, "floor_reflect_max", 0.95)) * 100)))
        self.spin_c0.setValue(int(round(float(getattr(room, "ceiling_reflect_min", 0.40)) * 100)))
        self.spin_c1.setValue(int(round(float(getattr(room, "ceiling_reflect_max", 0.70)) * 100)))
        motions = {normalize_motion(m) for m in (room.motions or list(MOTION_KINDS))}
        for key, check in self.motion_checks.items():
            check.setChecked(key in motions)
        self.spin_d0.setValue(float(sp.distance_min))
        self.spin_d1.setValue(float(sp.distance_max))
        self.spin_h0.setValue(float(getattr(sp, "height_min", -0.6)))
        self.spin_h1.setValue(float(getattr(sp, "height_max", 0.8)))
        self.spin_speed.setValue(float(getattr(sp, "motion_speed", 0.6)))
        self.spin_step.setValue(float(getattr(sp, "motion_step", 0.05)))
        self.spin_s0.setValue(float(sp.snr_min))
        self.spin_s1.setValue(float(sp.snr_max))
        self.check_exam.setChecked(bool(getattr(sp, "test_new_conditions", True)))
        self.spin_exam_rooms.setValue(int(round(float(getattr(sp, "test_room_share", 0.25)) * 100)))
        self.spin_exam_sectors.setValue(int(round(float(getattr(sp, "test_sector_share", 0.25)) * 100)))
        self.check_triples.setChecked(bool(getattr(sp, "allow_triples", False)))
        self.split_bar.set_values(float(sp.split_train), float(sp.split_val),
                                  float(getattr(sp, "split_test", 0.15)))
        self._sync_split_spins()

    def _sync_split_spins(self):
        values = self.split_bar.values()
        self._syncing_split = True
        try:
            for key, spin in self.split_spins.items():
                spin.setValue(int(round(values.get(key, 0.0) * 100)))
        finally:
            self._syncing_split = False

    def _on_split_bar_changed(self):
        self._sync_split_spins()
        self._on_param_changed()

    def _on_split_spin_changed(self, key, value):
        if self._loading or self._syncing_split or not self.controller.is_open:
            return
        self.split_bar.set_share(key, value / 100.0)

    def _name(self, ident):
        project = self.controller.project
        node = project.find_class(ident)
        return node.name if node is not None else str(ident)

    def _reload_scenarios(self):
        self.scenario_table.setRowCount(0)
        if not self.controller.is_open:
            return
        project = self.controller.project
        total = sum(s.mass for s in project.scenarios) or 1.0
        pairs = (project.coverage or {}).get("pairs", {})
        self.scenario_table.setRowCount(len(project.scenarios))
        for row, scenario in enumerate(project.scenarios):
            label = QtWidgets.QTableWidgetItem(scenario_label(project, scenario))
            label.setFlags(label.flags() & ~Qt.ItemIsEditable)
            label.setData(Qt.UserRole, scenario.id)
            self.scenario_table.setItem(row, 0, label)

            mass = QtWidgets.QDoubleSpinBox()
            mass.setRange(0.0, 10.0)
            mass.setDecimals(1)
            mass.setValue(float(scenario.mass))
            mass.valueChanged.connect(
                lambda value, ident=scenario.id: self._on_mass_changed(ident, value))
            self.scenario_table.setCellWidget(row, 1, mass)

            share = QtWidgets.QTableWidgetItem("{:.1f}".format(scenario.mass / total * 100))
            share.setFlags(share.flags() & ~Qt.ItemIsEditable)
            self.scenario_table.setItem(row, 2, share)

            if len(scenario.classes) >= 2:
                overlap = QtWidgets.QSpinBox()
                overlap.setRange(0, 100)
                overlap.setSuffix(" %")
                current = float(getattr(scenario, "overlap", -1.0))
                if current < 0:
                    current = float(project.sampling.overlap)
                overlap.setValue(int(round(current * 100)))
                overlap.valueChanged.connect(
                    lambda value, ident=scenario.id: self._on_overlap_changed(ident, value))
                self.scenario_table.setCellWidget(row, 3, overlap)
            else:
                dash = QtWidgets.QTableWidgetItem("—")
                dash.setFlags(dash.flags() & ~Qt.ItemIsEditable)
                self.scenario_table.setItem(row, 3, dash)

            combos = scenario_combos_count(project, scenario)
            item = QtWidgets.QTableWidgetItem(str(combos))
            item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            self.scenario_table.setItem(row, 4, item)

            stat = pairs.get(scenario.id)
            cov = QtWidgets.QTableWidgetItem(
                "{:.0f}%".format(stat["coverage"] * 100) if stat else "—")
            cov.setFlags(cov.flags() & ~Qt.ItemIsEditable)
            self.scenario_table.setItem(row, 5, cov)
        self.scenario_table.resizeColumnsToContents()

    def _reload_dynamic(self):
        if not self.controller.is_open:
            self.warn_label.setText("Проект не открыт.")
            self.coverage_view.setPlainText("")
            self.rooms_hint.setText("")
            self.btn_plan.setEnabled(False)
            self.btn_clear.setEnabled(False)
            return
        project = self.controller.project
        rooms = build_rooms(project.room, int(project.sampling.seed))
        per_room = max(1, int(project.sampling.budget) // max(1, len(rooms)))
        self.rooms_hint.setText("≈ {} сцен на комнату".format(per_room))

        has_plan = bool((project.plan or {}).get("scenes"))
        has_scenarios = any(s.mass > 0 and s.classes for s in project.scenarios)
        self.btn_plan.setEnabled(has_scenarios)
        self.btn_plan.setToolTip("" if has_scenarios else
                                 "Сначала добавьте хотя бы одну смесь групп")
        self.btn_clear.setEnabled(has_plan)

        parts = []
        if not has_scenarios:
            parts.append("Смесей нет — добавьте хотя бы одну смесь групп, затем соберите план.")
        ungrouped = [r for r in project.representatives if not r.class_id]
        if ungrouped:
            parts.append("Без группы (не участвуют в выборке): {}.".format(
                ", ".join(r.name for r in ungrouped[:8])))
        unmarked = [r for r in project.representatives
                    if r.class_id and r.id not in project.representative_ids_with_markings()]
        if unmarked:
            parts.append("Без разметки: {}.".format(", ".join(r.name for r in unmarked[:8])))
        unresolved = len(project.unresolved_markings())
        if unresolved:
            parts.append("Неразобранных меток: {}.".format(unresolved))
        tight = []
        mass_total = sum(s.mass for s in project.scenarios
                         if s.mass > 0 and all(usable_representatives(project, c)
                                               for c in s.classes)) or 1.0
        for scenario in project.scenarios:
            if scenario.mass <= 0 or not scenario.classes:
                continue
            if not all(usable_representatives(project, c) for c in scenario.classes):
                continue
            allowed = int(round(project.sampling.budget * scenario.mass / mass_total))
            limit = max_per_class_for_scenes(allowed, len(scenario.classes))
            if limit <= 0:
                continue
            if any(len(usable_representatives(project, c)) > limit for c in scenario.classes):
                tight.append("{} (до {} на группу)".format(
                    scenario_label(project, scenario), limit))
        if tight:
            parts.append("Для полного покрытия добавьте примеров: {}.".format("; ".join(tight[:3])))
        self.warn_label.setText(" ".join(parts) if parts else
                                "Комнат: {}. Примеров на группу для полного покрытия пар: {}.".format(
                                    len(rooms),
                                    max_instances_for_budget(project.sampling.budget,
                                                             len(project.leaf_classes()))))
        self.coverage_view.setPlainText(coverage_text(project.coverage))

    def _on_val_toggled(self, checked):
        if self._loading:
            return
        self.split_bar.set_val_enabled(bool(checked))

    def _on_param_changed(self, *_):
        if self._loading or not self.controller.is_open:
            return
        sp = self.controller.project.sampling
        room = self.controller.project.room
        sp.budget = int(self.spin_budget.value())
        sp.seed = int(self.spin_seed.value())
        sp.scene_duration = float(self.spin_duration.value())
        sp.fill = self.spin_fill.value() / 100.0
        room.rooms_count = int(self.spin_rooms.value())
        room.x_min = min(float(self.spin_x0.value()), float(self.spin_x1.value()) - 0.5)
        room.x_max = float(self.spin_x1.value())
        room.y_min = min(float(self.spin_y0.value()), float(self.spin_y1.value()) - 0.5)
        room.y_max = float(self.spin_y1.value())
        room.z_min = min(float(self.spin_z0.value()), float(self.spin_z1.value()) - 0.2)
        room.z_max = float(self.spin_z1.value())
        w0, w1 = self.spin_w0.value() / 100.0, self.spin_w1.value() / 100.0
        room.reflect_min, room.reflect_max = min(w0, w1), max(w0, w1)
        f0, f1 = self.spin_f0.value() / 100.0, self.spin_f1.value() / 100.0
        room.floor_reflect_min, room.floor_reflect_max = min(f0, f1), max(f0, f1)
        c0, c1 = self.spin_c0.value() / 100.0, self.spin_c1.value() / 100.0
        room.ceiling_reflect_min, room.ceiling_reflect_max = min(c0, c1), max(c0, c1)
        room.use_t60 = False
        sp.distance_min = min(float(self.spin_d0.value()), float(self.spin_d1.value()) - 0.2)
        sp.distance_max = float(self.spin_d1.value())
        h0, h1 = float(self.spin_h0.value()), float(self.spin_h1.value())
        sp.height_min, sp.height_max = min(h0, h1), max(h0, h1)
        sp.motion_speed = float(self.spin_speed.value())
        sp.motion_step = float(self.spin_step.value())
        sp.snr_min = min(float(self.spin_s0.value()), float(self.spin_s1.value()) - 1.0)
        sp.snr_max = float(self.spin_s1.value())
        sp.test_new_conditions = self.check_exam.isChecked()
        sp.test_room_share = self.spin_exam_rooms.value() / 100.0
        sp.test_sector_share = self.spin_exam_sectors.value() / 100.0
        sp.allow_triples = self.check_triples.isChecked()
        sp.max_polyphony = 3 if sp.allow_triples else 2
        values = self.split_bar.values()
        sp.split_train, sp.split_val, sp.split_test = values["train"], values["val"], values["test"]
        self.controller.touch()
        self._reload_scenarios()
        self._reload_dynamic()

    def _on_motion_toggled(self, *_):
        if self._loading or not self.controller.is_open:
            return
        enabled = [key for key, check in self.motion_checks.items() if check.isChecked()]
        if not enabled:
            enabled = ["static"]
            self.motion_checks["static"].setChecked(True)
        self.controller.project.room.motions = [normalize_motion(m) for m in enabled]
        self.controller.touch()
        self._reload_scenarios()
        self._reload_dynamic()

    def _on_mass_changed(self, scenario_id, value):
        if self._loading or not self.controller.is_open:
            return
        scenario = next((s for s in self.controller.project.scenarios if s.id == scenario_id), None)
        if scenario is None:
            return
        scenario.mass = float(value)
        self.controller.touch()
        self._reload_scenarios()
        self._reload_dynamic()

    def _on_overlap_changed(self, scenario_id, value):
        if self._loading or not self.controller.is_open:
            return
        scenario = next((s for s in self.controller.project.scenarios if s.id == scenario_id), None)
        if scenario is None:
            return
        scenario.overlap = value / 100.0
        self.controller.touch()
        self._reload_scenarios()
        self._reload_dynamic()

    def build(self):
        if not self.controller.is_open:
            return
        project = self.controller.project
        if not project.representatives:
            QtWidgets.QMessageBox.warning(self, "Нет данных", "Добавьте классы и разметку.")
            return
        if not any(s.mass > 0 and s.classes for s in project.scenarios):
            QtWidgets.QMessageBox.warning(
                self, "Нет смесей",
                "Сначала добавьте хотя бы одну смесь групп: без смесей план собрать нельзя.")
            return
        try:
            result = build_plan(project)
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка сборки плана", str(exc))
            return
        if not result.get("scenes"):
            QtWidgets.QMessageBox.warning(
                self, "План пуст",
                "Не удалось построить ни одной сцены. Проверьте смеси, разметку и доли частей.")
        project.plan = result
        project.coverage = result["coverage"]
        self.controller.save()
        self._reload_scenarios()
        self._reload_dynamic()
        self.changed_callback()

    def clear(self):
        if not self.controller.is_open:
            return
        self.controller.project.plan = {}
        self.controller.project.coverage = {}
        self.controller.save()
        self._reload_scenarios()
        self._reload_dynamic()
        self.changed_callback()

    def add_scenario(self):
        if not self.controller.is_open:
            return
        project = self.controller.project
        if not project.classes:
            QtWidgets.QMessageBox.warning(self, "Нет групп",
                                          "Сначала создайте группы в разделе «Классы».")
            return
        dialog = ScenarioDialog(project, self)
        if exec_dialog(dialog) != QtWidgets.QDialog.Accepted:
            return
        values = dialog.values()
        key = tuple(sorted(values["classes"]))
        if any(tuple(sorted(s.classes)) == key for s in project.scenarios):
            QtWidgets.QMessageBox.warning(self, "Уже есть", "Такая смесь уже существует.")
            return
        scenario = Scenario("s_" + uuid.uuid4().hex[:6], list(values["classes"]),
                            values["mass"], values["overlap"])
        project.scenarios.append(scenario)
        self.controller.touch()
        self._reload_scenarios()
        self._reload_dynamic()
        self.changed_callback()

    def delete_scenario(self):
        row = self.scenario_table.currentRow()
        if row < 0 or not self.controller.is_open:
            return
        item = self.scenario_table.item(row, 0)
        if item is None:
            return
        ident = item.data(Qt.UserRole)
        self.controller.project.scenarios = [
            s for s in self.controller.project.scenarios if s.id != ident]
        self.controller.touch()
        self._reload_scenarios()
        self._reload_dynamic()
        self.changed_callback()

    def balance(self):
        if not self.controller.is_open:
            return
        for scenario in self.controller.project.scenarios:
            scenario.mass = float(len(scenario.classes))
        self.controller.touch()
        self._reload_scenarios()
        self._reload_dynamic()
        self.changed_callback()

    def regenerate(self):
        if not self.controller.is_open:
            return
        project = self.controller.project
        old = {tuple(sorted(s.classes)): s for s in project.scenarios}
        groups = [c.id for c in project.classes]

        def make(classes, mass):
            key = tuple(sorted(classes))
            previous = old.get(key)
            scenario = Scenario("s_" + uuid.uuid4().hex[:6], list(classes),
                                previous.mass if previous else mass,
                                previous.overlap if previous else
                                (0.5 if len(classes) >= 2 else 0.0))
            return scenario

        rebuilt = [make([cid], 1.0) for cid in groups]
        for i in range(len(groups)):
            for j in range(i + 1, len(groups)):
                rebuilt.append(make([groups[i], groups[j]], 2.0))
        if self.check_triples.isChecked():
            for i in range(len(groups)):
                for j in range(i + 1, len(groups)):
                    for k in range(j + 1, len(groups)):
                        rebuilt.append(make([groups[i], groups[j], groups[k]], 1.0))
        project.scenarios = rebuilt
        self.controller.touch()
        self._reload_scenarios()
        self._reload_dynamic()
        self.changed_callback()

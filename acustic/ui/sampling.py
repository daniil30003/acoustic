# -*- coding: utf-8 -*-
"""Вкладка «Выборка»: простые слова, связанные ползунки, экзамен в новых условиях."""

from ..qt import QtWidgets, QtGui, Qt, QtCore, Signal, exec_dialog
from ..sampling.plan import (build_plan, max_instances_for_budget,
                             max_per_class_for_scenes, usable_representatives)
from ..sampling.coverage import coverage_text
from ..sampling.space import room_cells

MOTIONS = [("static", "Звук на месте"), ("linear", "Звук движется ровно"), ("walk", "Звук ходит")]

TIPS = {
    "budget": "Сколько всего примеров (сцен) сделать.",
    "seed": "Одинаковое зерно даёт одинаковый результат — удобно повторить.",
    "duration": "Длина одного примера в секундах.",
    "poly": "Сколько звуков могут звучать одновременно в одном примере.",
    "overlap": "Как часто второй звук начинается, пока первый ещё идёт.",
    "reflect": "Насколько стены отбрасывают звук: 0% — вата, 100% — зеркало.",
    "bins": "На сколько шагов делим диапазон размеров комнаты.",
    "replicates": "Сколько разных комнат сделать на каждый шаг размеров.",
    "sectors": "На сколько сторон делим круг вокруг микрофона.",
    "distance": "Как далеко от микрофона ставить звук, в метрах.",
    "elevation": "Насколько звук выше или ниже микрофона, в градусах.",
    "snr": "Насколько звук громче фона, в децибелах.",
    "split": "Обучение — учим, проверка — подбираем настройки, экзамен — финальный тест.",
    "exam": "Экзамен получит свои комнаты и свои стороны, которых не было в обучении.",
    "triples": "Смеси из трёх классов сразу. Сложнее, требует больше примеров.",
}


def _tip(widget, key):
    widget.setToolTip(TIPS.get(key, ""))


class ScenarioDialog(QtWidgets.QDialog):
    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Новая смесь")
        self.resize(430, 220)
        layout = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        leaves = project.leaf_classes()
        self.combos = []
        for index, title in enumerate(("Первый класс:", "Второй класс:", "Третий класс:")):
            combo = QtWidgets.QComboBox()
            if index:
                combo.addItem("(не нужен)", "")
            for leaf in leaves:
                combo.addItem(project.class_path(leaf.id), leaf.id)
            form.addRow(title, combo)
            self.combos.append(combo)
        self.mass_spin = QtWidgets.QDoubleSpinBox()
        self.mass_spin.setRange(0.0, 10.0)
        self.mass_spin.setDecimals(1)
        self.mass_spin.setValue(2.0)
        self.mass_spin.setToolTip("Вес: во сколько раз чаще делать эту смесь.")
        form.addRow("Вес (как часто):", self.mass_spin)
        layout.addLayout(form)
        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _validate(self):
        chosen = [c.currentData() for c in self.combos if c.currentData()]
        if not chosen:
            QtWidgets.QMessageBox.warning(self, "Ошибка", "Выберите хотя бы один класс")
            return
        if len(set(chosen)) != len(chosen):
            QtWidgets.QMessageBox.warning(self, "Ошибка", "Классы должны различаться")
            return
        self.accept()

    def values(self):
        chosen = []
        for combo in self.combos:
            value = combo.currentData()
            if value and value not in chosen:
                chosen.append(value)
        return {"classes": chosen, "mass": float(self.mass_spin.value())}


class SplitSliders(QtWidgets.QWidget):
    """Три ползунка, которые всегда в сумме дают 100%."""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._guard = False
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._rows = []
        for key, label in (("train", "Обучение"), ("val", "Проверка"), ("test", "Экзамен")):
            row = QtWidgets.QHBoxLayout()
            name = QtWidgets.QLabel(label)
            name.setMinimumWidth(90)
            slider = QtWidgets.QSlider(Qt.Horizontal)
            slider.setRange(0, 100)
            percent = QtWidgets.QLabel("0%")
            percent.setMinimumWidth(44)
            percent.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            row.addWidget(name)
            row.addWidget(slider, 1)
            row.addWidget(percent)
            layout.addLayout(row)
            self._rows.append((key, slider, percent))
            slider.valueChanged.connect(lambda value, k=key: self._on_change(k, value))

    def set_values(self, train, val, test):
        self._guard = True
        values = {"train": int(round(train * 100)), "val": int(round(val * 100)),
                  "test": int(round(test * 100))}
        for key, slider, _ in self._rows:
            slider.setValue(values[key])
        self._guard = False
        self._refresh_labels()

    def values(self):
        return {key: slider.value() / 100.0 for key, slider, _ in self._rows}

    def _on_change(self, changed, value):
        if self._guard:
            return
        self._guard = True
        others = [row for row in self._rows if row[0] != changed]
        rest = 100 - value
        old_sum = sum(row[1].value() for row in others)
        if old_sum <= 0:
            half = rest // 2
            others[0][1].setValue(half)
            others[1][1].setValue(rest - half)
        else:
            scaled = [int(round(row[1].value() * rest / float(old_sum))) for row in others]
            scaled[1] = rest - scaled[0]
            for row, new_value in zip(others, scaled):
                row[1].setValue(max(0, min(100, new_value)))
        self._guard = False
        self._refresh_labels()
        self.changed.emit()

    def _refresh_labels(self):
        for _key, slider, label in self._rows:
            label.setText("{}%".format(slider.value()))


class SamplingTab(QtWidgets.QWidget):
    def __init__(self, controller, changed_callback, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.changed_callback = changed_callback
        self._loading = False
        self._build_ui()
        self.refresh()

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

    def _pair(self, a, b):
        box = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(a)
        layout.addWidget(b)
        return box

    def _wrap(self, layout):
        box = QtWidgets.QWidget()
        box.setLayout(layout)
        return box

    def _build_ui(self):
        root = QtWidgets.QHBoxLayout(self)
        left = QtWidgets.QScrollArea()
        left.setWidgetResizable(True)
        left.setFrameShape(QtWidgets.QFrame.NoFrame)
        left.setMinimumWidth(300)
        left.setMaximumWidth(352)
        left.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        panel = QtWidgets.QWidget()
        form = QtWidgets.QVBoxLayout(panel)
        form.setContentsMargins(6, 6, 10, 6)

        def group(title):
            box = QtWidgets.QGroupBox(title)
            layout = QtWidgets.QFormLayout(box)
            form.addWidget(box)
            return layout

        howmany = group("Сколько и какие примеры")
        self.spin_budget = self._int(20, 20000, 10)
        self.spin_seed = self._int(1, 999999, 1)
        self.spin_duration = self._float(2.0, 60.0, 0.5, 1)
        self.spin_poly = self._int(1, 4, 1)
        self.spin_overlap = self._float(0.0, 1.0, 0.05, 2)
        howmany.addRow("Сколько примеров сделать:", self.spin_budget)
        howmany.addRow("Число-зерно (повтор):", self.spin_seed)
        howmany.addRow("Длина примера, с:", self.spin_duration)
        howmany.addRow("Звуков одновременно:", self.spin_poly)
        howmany.addRow("Доля накладок:", self.spin_overlap)
        for widget, key in ((self.spin_budget, "budget"), (self.spin_seed, "seed"),
                            (self.spin_duration, "duration"), (self.spin_poly, "poly"),
                            (self.spin_overlap, "overlap")):
            _tip(widget, key)

        room = group("Комната")
        self.spin_x0 = self._float(2.5, 30.0, 0.5, 1)
        self.spin_x1 = self._float(2.5, 40.0, 0.5, 1)
        self.spin_y0 = self._float(2.0, 30.0, 0.5, 1)
        self.spin_y1 = self._float(2.0, 40.0, 0.5, 1)
        self.spin_z0 = self._float(2.2, 12.0, 0.1, 1)
        self.spin_z1 = self._float(2.2, 15.0, 0.1, 1)
        self.spin_r0 = QtWidgets.QSpinBox()
        self.spin_r0.setRange(2, 95)
        self.spin_r0.setSuffix(" %")
        self.spin_r1 = QtWidgets.QSpinBox()
        self.spin_r1.setRange(5, 98)
        self.spin_r1.setSuffix(" %")
        self.spin_bins = self._int(1, 4, 1)
        self.spin_rep = self._int(1, 10, 1)
        room.addRow("Ширина от / до, м:", self._pair(self.spin_x0, self.spin_x1))
        room.addRow("Глубина от / до, м:", self._pair(self.spin_y0, self.spin_y1))
        room.addRow("Высота от / до, м:", self._pair(self.spin_z0, self.spin_z1))
        room.addRow("Стены отражают от / до:", self._pair(self.spin_r0, self.spin_r1))
        room.addRow("Шагов размеров:", self.spin_bins)
        room.addRow("Комнат на шаг:", self.spin_rep)
        self.motion_checks = {}
        motion_row = QtWidgets.QHBoxLayout()
        for key, label in MOTIONS:
            check = QtWidgets.QCheckBox(label)
            self.motion_checks[key] = check
            check.toggled.connect(self._on_motion_toggled)
            motion_row.addWidget(check)
        room.addRow("Движение звука:", self._wrap(motion_row))
        for widget, key in ((self.spin_r0, "reflect"), (self.spin_r1, "reflect"),
                            (self.spin_bins, "bins"), (self.spin_rep, "replicates")):
            _tip(widget, key)

        space = group("Где стоит звук")
        self.spin_sectors = self._int(4, 24, 1)
        self.spin_d0 = self._float(0.3, 20.0, 0.1, 1)
        self.spin_d1 = self._float(0.3, 30.0, 0.1, 1)
        self.spin_e0 = self._float(-80.0, 0.0, 1.0, 0)
        self.spin_e1 = self._float(0.0, 85.0, 1.0, 0)
        self.spin_s0 = self._float(-10.0, 40.0, 1.0, 0)
        self.spin_s1 = self._float(0.0, 60.0, 1.0, 0)
        space.addRow("Сторон вокруг микрофона:", self.spin_sectors)
        space.addRow("Расстояние от / до, м:", self._pair(self.spin_d0, self.spin_d1))
        space.addRow("Высота над микрофоном от / до, град:", self._pair(self.spin_e0, self.spin_e1))
        space.addRow("Громче фона от / до, дБ:", self._pair(self.spin_s0, self.spin_s1))
        for widget, key in ((self.spin_sectors, "sectors"), (self.spin_d0, "distance"),
                            (self.spin_d1, "distance"), (self.spin_e0, "elevation"),
                            (self.spin_e1, "elevation"), (self.spin_s0, "snr"),
                            (self.spin_s1, "snr")):
            _tip(widget, key)

        split = group("Кому достанутся звуки")
        self.split_sliders = SplitSliders()
        _tip(self.split_sliders, "split")
        split.addRow(self.split_sliders)
        self.check_exam = QtWidgets.QCheckBox("Экзамен в новых условиях")
        _tip(self.check_exam, "exam")
        split.addRow(self.check_exam)
        self.spin_exam_rooms = QtWidgets.QSpinBox()
        self.spin_exam_rooms.setRange(5, 50)
        self.spin_exam_rooms.setSuffix(" %")
        self.spin_exam_rooms.setToolTip("Сколько комнат оставить только для экзамена.")
        self.spin_exam_sectors = QtWidgets.QSpinBox()
        self.spin_exam_sectors.setRange(5, 50)
        self.spin_exam_sectors.setSuffix(" %")
        self.spin_exam_sectors.setToolTip("Сколько сторон оставить только для экзамена.")
        split.addRow("Комнат только экзамену:", self.spin_exam_rooms)
        split.addRow("Сторон только экзамену:", self.spin_exam_sectors)

        actions = QtWidgets.QVBoxLayout()
        self.btn_plan = QtWidgets.QPushButton("Собрать план")
        self.btn_clear = QtWidgets.QPushButton("Очистить план")
        actions.addWidget(self.btn_plan)
        actions.addWidget(self.btn_clear)
        form.addLayout(actions)
        form.addStretch(1)
        left.setWidget(panel)
        root.addWidget(left)

        right = QtWidgets.QVBoxLayout()
        self.warn_label = QtWidgets.QLabel("")
        self.warn_label.setWordWrap(True)
        self.warn_label.setProperty("role", "warn")
        right.addWidget(self.warn_label)

        self.scenario_table = QtWidgets.QTableWidget()
        self.scenario_table.setColumnCount(5)
        self.scenario_table.setHorizontalHeaderLabels(
            ["Смесь", "Вес", "Доля, %", "Комбинаций", "Покрыто"])
        self.scenario_table.setMaximumHeight(220)
        self.scenario_table.horizontalHeader().setStretchLastSection(True)
        right.addWidget(self.scenario_table)

        scenario_buttons = QtWidgets.QHBoxLayout()
        self.btn_scn_add = QtWidgets.QPushButton("Добавить смесь")
        self.btn_scn_del = QtWidgets.QPushButton("Убрать смесь")
        self.btn_scn_balance = QtWidgets.QPushButton("Выровнять веса")
        self.btn_scn_regen = QtWidgets.QPushButton("Пересобрать из классов")
        for btn in (self.btn_scn_add, self.btn_scn_del, self.btn_scn_balance, self.btn_scn_regen):
            scenario_buttons.addWidget(btn)
        self.check_triples = QtWidgets.QCheckBox("Тройные смеси")
        _tip(self.check_triples, "triples")
        scenario_buttons.addWidget(self.check_triples)
        scenario_buttons.addStretch(1)
        right.addLayout(scenario_buttons)

        self.coverage_view = QtWidgets.QPlainTextEdit()
        self.coverage_view.setReadOnly(True)
        self.coverage_view.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.coverage_view.setMaximumHeight(230)
        right.addWidget(self.coverage_view)

        self.plan_table = QtWidgets.QTableWidget()
        self.plan_table.setColumnCount(9)
        self.plan_table.setHorizontalHeaderLabels(
            ["Пример", "Смесь", "Часть", "Комната, м", "Эхо, с", "Движение",
             "Звуков", "Громче фона, дБ", "Новые условия"])
        self.plan_table.horizontalHeader().setStretchLastSection(True)
        right.addWidget(self.plan_table, 1)

        right_wrap = QtWidgets.QWidget()
        right_wrap.setLayout(right)
        root.addWidget(right_wrap, 1)

        self.btn_plan.clicked.connect(self.build)
        self.btn_clear.clicked.connect(self.clear)
        self.btn_scn_add.clicked.connect(self.add_scenario)
        self.btn_scn_del.clicked.connect(self.delete_scenario)
        self.btn_scn_balance.clicked.connect(self.balance)
        self.btn_scn_regen.clicked.connect(self.regenerate)
        self.plan_table.itemDoubleClicked.connect(self._on_plan_double_click)
        self.split_sliders.changed.connect(self._on_param_changed)
        self.check_exam.toggled.connect(self._on_param_changed)
        self.check_triples.toggled.connect(self._on_triples_toggled)
        for spin in (self.spin_budget, self.spin_seed, self.spin_duration, self.spin_poly,
                     self.spin_overlap, self.spin_x0, self.spin_x1, self.spin_y0, self.spin_y1,
                     self.spin_z0, self.spin_z1, self.spin_r0, self.spin_r1,
                     self.spin_bins, self.spin_rep, self.spin_sectors, self.spin_d0,
                     self.spin_d1, self.spin_e0, self.spin_e1, self.spin_s0, self.spin_s1,
                     self.spin_exam_rooms, self.spin_exam_sectors):
            spin.valueChanged.connect(self._on_param_changed)
        self._lock_spins()

    def _lock_spins(self):
        """Спинбоксы: без стрелок и без изменения колесом мыши."""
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
        self.spin_poly.setValue(int(sp.max_polyphony))
        self.spin_overlap.setValue(float(sp.overlap))
        self.spin_x0.setValue(float(room.x_min))
        self.spin_x1.setValue(float(room.x_max))
        self.spin_y0.setValue(float(room.y_min))
        self.spin_y1.setValue(float(room.y_max))
        self.spin_z0.setValue(float(room.z_min))
        self.spin_z1.setValue(float(room.z_max))
        self.spin_r0.setValue(int(round(getattr(room, "reflect_min", 0.35) * 100)))
        self.spin_r1.setValue(int(round(getattr(room, "reflect_max", 0.75) * 100)))
        self.spin_bins.setValue(int(room.bins))
        self.spin_rep.setValue(int(room.replicates))
        for key, check in self.motion_checks.items():
            check.setChecked(key in room.motions)
        self.spin_sectors.setValue(int(sp.azimuth_sectors))
        self.spin_d0.setValue(float(sp.distance_min))
        self.spin_d1.setValue(float(sp.distance_max))
        self.spin_e0.setValue(float(sp.elevation_min))
        self.spin_e1.setValue(float(sp.elevation_max))
        self.spin_s0.setValue(float(sp.snr_min))
        self.spin_s1.setValue(float(sp.snr_max))
        self.check_exam.setChecked(bool(getattr(sp, "test_new_conditions", True)))
        self.spin_exam_rooms.setValue(int(round(getattr(sp, "test_room_share", 0.25) * 100)))
        self.spin_exam_sectors.setValue(int(round(getattr(sp, "test_sector_share", 0.25) * 100)))
        self.check_triples.setChecked(bool(getattr(sp, "allow_triples", False)))
        self.split_sliders.set_values(float(sp.split_train), float(sp.split_val),
                                      float(getattr(sp, "split_test", 0.15)))

    def _reload_scenarios(self):
        self.scenario_table.setRowCount(0)
        if not self.controller.is_open:
            return
        project = self.controller.project
        total = sum(s.mass for s in project.scenarios) or 1.0
        pairs = (project.coverage or {}).get("pairs", {})
        self.scenario_table.setRowCount(len(project.scenarios))
        for row, scenario in enumerate(project.scenarios):
            names = " + ".join(
                (project.find_class(c).name if project.find_class(c) else c)
                for c in scenario.classes)
            label = QtWidgets.QTableWidgetItem(names)
            label.setFlags(label.flags() & ~Qt.ItemIsEditable)
            label.setData(Qt.UserRole, scenario.id)
            self.scenario_table.setItem(row, 0, label)
            mass = QtWidgets.QDoubleSpinBox()
            mass.setRange(0.0, 10.0)
            mass.setDecimals(1)
            mass.setValue(float(scenario.mass))
            mass.setToolTip("Вес: во сколько раз чаще делать эту смесь")
            mass.valueChanged.connect(
                lambda value, ident=scenario.id: self._on_mass_changed(ident, value))
            self.scenario_table.setCellWidget(row, 1, mass)
            share = QtWidgets.QTableWidgetItem("{:.1f}".format(scenario.mass / total * 100))
            share.setFlags(share.flags() & ~Qt.ItemIsEditable)
            self.scenario_table.setItem(row, 2, share)
            pools = [usable_representatives(project, c) for c in scenario.classes]
            total_pairs = 1
            for group in pools:
                total_pairs *= len(group)
            if not pools:
                total_pairs = 0
            pairs_item = QtWidgets.QTableWidgetItem(str(total_pairs))
            pairs_item.setFlags(pairs_item.flags() & ~Qt.ItemIsEditable)
            self.scenario_table.setItem(row, 3, pairs_item)
            stat = pairs.get(scenario.id)
            cov_item = QtWidgets.QTableWidgetItem(
                "{:.0f}%".format(stat["coverage"] * 100) if stat else "—")
            cov_item.setFlags(cov_item.flags() & ~Qt.ItemIsEditable)
            self.scenario_table.setItem(row, 4, cov_item)
        self.scenario_table.resizeColumnsToContents()

    def _reload_dynamic(self):
        if not self.controller.is_open:
            self.warn_label.setText("Проект не открыт.")
            self.coverage_view.setPlainText("")
            self.plan_table.setRowCount(0)
            return
        project = self.controller.project
        leaves = project.leaf_classes()
        k = len(leaves)
        n_max = max_instances_for_budget(project.sampling.budget, k) if k else 0
        unmarked = [r for r in project.representatives
                    if r.id not in project.representative_ids_with_markings()]
        noclass = [r for r in project.representatives if not r.class_id]
        unresolved = len(project.unresolved_markings())
        parts = []
        if unmarked:
            parts.append("Без разметки и потому не участвуют: {}.".format(
                ", ".join(r.name for r in unmarked[:8])))
        if noclass:
            parts.append("Без класса и потому не участвуют: {} — назначьте класс.".format(
                ", ".join(r.name for r in noclass[:8])))
        if unresolved:
            parts.append("Неразобранных меток: {} — они не участвуют.".format(unresolved))
        tight = []
        mass_total = sum(s.mass for s in project.scenarios) or 1.0
        for scenario in project.scenarios:
            allowed = int(round(project.sampling.budget * scenario.mass / mass_total))
            limit = max_per_class_for_scenes(allowed, len(scenario.classes))
            if any(len(usable_representatives(project, c)) > limit for c in scenario.classes):
                tight.append("{} (до {} звуков на класс)".format(
                    " + ".join(scenario.classes), limit))
        if tight:
            parts.append("Чтобы покрыть все комбинации, добавьте примеров или уберите "
                         "звуки из смесей: {}.".format("; ".join(tight[:3])))
        self.warn_label.setText(" ".join(parts) if parts else
                                "Комнат в пуле: {}. Примеров хватит на {} звуков на класс "
                                "с полным покрытием пар.".format(
                                    len(room_cells(project.room)) * project.room.replicates, n_max))
        self.coverage_view.setPlainText(coverage_text(project.coverage))

        scenes = (project.plan or {}).get("scenes", [])
        names = {"train": "обучение", "val": "проверка", "test": "экзамен"}
        self.plan_table.setRowCount(min(len(scenes), 300))
        for row, scene in enumerate(scenes[:300]):
            values = [scene["id"], " + ".join(scene["classes"]),
                      names.get(scene.get("split", "train"), scene.get("split", "")),
                      "{:.1f} x {:.1f} x {:.1f}".format(*scene["room"]["dims"]),
                      "{:.2f}".format(scene["room"].get("t60", 0.0)), scene["room"]["motion"],
                      str(len(scene["sources"])), "{:.0f}".format(scene["snr"]),
                      "да" if scene["room"].get("held_out") else "нет"]
            for col, value in enumerate(values):
                item = QtWidgets.QTableWidgetItem(value)
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                if col == 0:
                    item.setData(Qt.UserRole, scene["id"])
                self.plan_table.setItem(row, col, item)
        self.plan_table.resizeColumnsToContents()

    def _on_param_changed(self, *_):
        if self._loading or not self.controller.is_open:
            return
        sp = self.controller.project.sampling
        room = self.controller.project.room
        sp.budget = int(self.spin_budget.value())
        sp.seed = int(self.spin_seed.value())
        sp.scene_duration = float(self.spin_duration.value())
        sp.max_polyphony = int(self.spin_poly.value())
        sp.overlap = float(self.spin_overlap.value())
        room.x_min = min(float(self.spin_x0.value()), float(self.spin_x1.value()) - 0.5)
        room.x_max = float(self.spin_x1.value())
        room.y_min = min(float(self.spin_y0.value()), float(self.spin_y1.value()) - 0.5)
        room.y_max = float(self.spin_y1.value())
        room.z_min = min(float(self.spin_z0.value()), float(self.spin_z1.value()) - 0.2)
        room.z_max = float(self.spin_z1.value())
        r0, r1 = self.spin_r0.value() / 100.0, self.spin_r1.value() / 100.0
        room.reflect_min = min(r0, r1 - 0.02)
        room.reflect_max = max(r1, r0 + 0.02)
        room.bins = int(self.spin_bins.value())
        room.replicates = int(self.spin_rep.value())
        sp.azimuth_sectors = int(self.spin_sectors.value())
        sp.distance_min = min(float(self.spin_d0.value()), float(self.spin_d1.value()) - 0.2)
        sp.distance_max = float(self.spin_d1.value())
        sp.elevation_min = min(float(self.spin_e0.value()), float(self.spin_e1.value()) - 1.0)
        sp.elevation_max = float(self.spin_e1.value())
        sp.snr_min = min(float(self.spin_s0.value()), float(self.spin_s1.value()) - 1.0)
        sp.snr_max = float(self.spin_s1.value())
        sp.test_new_conditions = self.check_exam.isChecked()
        sp.test_room_share = self.spin_exam_rooms.value() / 100.0
        sp.test_sector_share = self.spin_exam_sectors.value() / 100.0
        sp.allow_triples = self.check_triples.isChecked()
        values = self.split_sliders.values()
        sp.split_train = values["train"]
        sp.split_val = values["val"]
        sp.split_test = values["test"]
        self.controller.touch()
        self._reload_scenarios()
        self._reload_dynamic()

    def _on_triples_toggled(self, *_):
        if self._loading or not self.controller.is_open:
            return
        if self.check_triples.isChecked() and self.spin_poly.value() < 3:
            self.spin_poly.setValue(3)
        self._on_param_changed()

    def _on_motion_toggled(self, *_):
        if self._loading or not self.controller.is_open:
            return
        enabled = [key for key, check in self.motion_checks.items() if check.isChecked()]
        if not enabled:
            enabled = ["static"]
            self.motion_checks["static"].setChecked(True)
        self.controller.project.room.motions = enabled
        self.controller.touch()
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

    def build(self):
        if not self.controller.is_open:
            return
        if not self.controller.project.representatives:
            QtWidgets.QMessageBox.warning(self, "Нет данных", "Добавьте представителей и разметку.")
            return
        try:
            result = build_plan(self.controller.project)
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка сборки плана", str(exc))
            return
        self.controller.project.plan = result
        self.controller.project.coverage = result["coverage"]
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

    def add_scenario(self):
        if not self.controller.is_open:
            return
        dialog = ScenarioDialog(self.controller.project, self)
        if exec_dialog(dialog) != QtWidgets.QDialog.Accepted:
            return
        values = dialog.values()
        key = "+".join(values["classes"])
        if any("+".join(s.classes) == key for s in self.controller.project.scenarios):
            QtWidgets.QMessageBox.warning(self, "Уже есть", "Такая смесь уже существует.")
            return
        from ..model.schema import Scenario
        import uuid
        self.controller.project.scenarios.append(
            Scenario("s_" + uuid.uuid4().hex[:6], values["classes"], values["mass"]))
        self.controller.touch()
        self._reload_scenarios()
        self._reload_dynamic()

    def delete_scenario(self):
        row = self.scenario_table.currentRow()
        if row < 0 or not self.controller.is_open:
            return
        item = self.scenario_table.item(row, 0)
        if item is None:
            return
        scenario_id = item.data(Qt.UserRole)
        self.controller.project.scenarios = [
            s for s in self.controller.project.scenarios if s.id != scenario_id]
        self.controller.touch()
        self._reload_scenarios()
        self._reload_dynamic()

    def balance(self):
        if not self.controller.is_open:
            return
        for scenario in self.controller.project.scenarios:
            scenario.mass = float(len(scenario.classes))
        self.controller.touch()
        self._reload_scenarios()
        self._reload_dynamic()

    def regenerate(self):
        if not self.controller.is_open:
            return
        project = self.controller.project
        old = {"+".join(s.classes): s.mass for s in project.scenarios}
        leaves = [c.id for c in project.leaf_classes()]
        from ..model.schema import Scenario
        import uuid

        def make(classes, default_mass):
            key = "+".join(classes)
            return Scenario("s_" + uuid.uuid4().hex[:6], classes, old.get(key, default_mass))

        rebuilt = [make([cid], 1.0) for cid in leaves]
        for i in range(len(leaves)):
            for j in range(i + 1, len(leaves)):
                rebuilt.append(make([leaves[i], leaves[j]], 2.0))
        if self.check_triples.isChecked():
            for i in range(len(leaves)):
                for j in range(i + 1, len(leaves)):
                    for k in range(j + 1, len(leaves)):
                        rebuilt.append(make([leaves[i], leaves[j], leaves[k]], 1.0))
        project.scenarios = rebuilt
        self.controller.touch()
        self._reload_scenarios()
        self._reload_dynamic()

    def _on_plan_double_click(self, item):
        scene_id = self.plan_table.item(item.row(), 0).data(Qt.UserRole)
        scenes = (self.controller.project.plan or {}).get("scenes", [])
        scene = next((s for s in scenes if s["id"] == scene_id), None)
        if scene is None:
            return
        names = {"train": "обучение", "val": "проверка", "test": "экзамен"}
        lines = [
            "Пример: {}   часть: {}".format(scene["id"], names.get(scene.get("split"), "")),
            "Комната: {} м, стены отражают {:.0f}%, эхо {:.2f} с".format(
                " x ".join("{:.2f}".format(v) for v in scene["room"]["dims"]),
                scene["room"].get("reflect", 0.0) * 100, scene["room"].get("t60", 0.0)),
            "Новые условия: {}".format("да" if scene["room"].get("held_out") else "нет"),
            "Движение: {}   громче фона: {:.0f} дБ".format(scene["room"]["motion"], scene["snr"]),
            "",
            "Звуки:",
        ]
        for source in scene["sources"]:
            rep = self.controller.project.find_representative(source["representative_id"])
            lines.append(
                "  {} из записи {}  {:.2f} → {:.2f} с   сторона {:.0f}°  высота {:.0f}°  "
                "дистанция {:.2f} м".format(
                    rep.name if rep else source["representative_id"], source["recording_id"],
                    source["onset"], source["offset"], source["doa"]["azimuth"],
                    source["doa"]["elevation"], source["doa"]["distance"]))
        view = QtWidgets.QPlainTextEdit()
        view.setReadOnly(True)
        view.setPlainText("\n".join(lines))
        view.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("Пример " + scene["id"])
        dialog.resize(840, 440)
        layout = QtWidgets.QVBoxLayout(dialog)
        layout.addWidget(view)
        exec_dialog(dialog)

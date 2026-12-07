# -*- coding: utf-8 -*-
"""Вкладка «Выборка»: комнаты, сценарии над классами, план, покрытие."""

from ..qt import QtWidgets, QtGui, Qt, exec_dialog
from ..sampling.plan import build_plan, max_instances_for_budget, usable_representatives
from ..sampling.coverage import coverage_text
from ..sampling.space import room_cells

MOTIONS = [("static", "Статичный"), ("linear", "Линейный"), ("walk", "Ходьба")]


class ScenarioDialog(QtWidgets.QDialog):
    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Новый сценарий")
        self.resize(420, 200)
        layout = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        leaves = project.leaf_classes()
        self.combo_a = QtWidgets.QComboBox()
        self.combo_b = QtWidgets.QComboBox()
        self.combo_b.addItem("(одиночный класс)", "")
        for leaf in leaves:
            self.combo_a.addItem(project.class_path(leaf.id), leaf.id)
            self.combo_b.addItem(project.class_path(leaf.id), leaf.id)
        self.mass_spin = QtWidgets.QDoubleSpinBox()
        self.mass_spin.setRange(0.0, 10.0)
        self.mass_spin.setDecimals(1)
        self.mass_spin.setValue(2.0)
        form.addRow("Класс A:", self.combo_a)
        form.addRow("Класс B:", self.combo_b)
        form.addRow("Масса:", self.mass_spin)
        layout.addLayout(form)
        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _validate(self):
        a = self.combo_a.currentData()
        b = self.combo_b.currentData()
        if not a:
            QtWidgets.QMessageBox.warning(self, "Ошибка", "Выберите класс A")
            return
        if b and b == a:
            QtWidgets.QMessageBox.warning(self, "Ошибка", "Классы должны различаться")
            return
        self.accept()

    def values(self):
        a = self.combo_a.currentData()
        b = self.combo_b.currentData()
        return {"classes": [a, b] if b and b != a else [a], "mass": float(self.mass_spin.value())}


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
        left.setMinimumWidth(330)
        left.setMaximumWidth(400)
        panel = QtWidgets.QWidget()
        form = QtWidgets.QVBoxLayout(panel)

        def group(title):
            box = QtWidgets.QGroupBox(title)
            layout = QtWidgets.QFormLayout(box)
            form.addWidget(box)
            return layout

        budget = group("Бюджет и сцена")
        self.spin_budget = self._int(20, 20000, 10)
        self.spin_seed = self._int(1, 999999, 1)
        self.spin_duration = self._float(2.0, 60.0, 0.5, 1)
        self.spin_poly = self._int(1, 4, 1)
        self.spin_overlap = self._float(0.0, 1.0, 0.05, 2)
        budget.addRow("Сцен всего:", self.spin_budget)
        budget.addRow("Seed:", self.spin_seed)
        budget.addRow("Длительность сцены, с:", self.spin_duration)
        budget.addRow("Макс. полифония:", self.spin_poly)
        budget.addRow("Доля перекрытий:", self.spin_overlap)

        room = group("Комнаты")
        self.spin_x0 = self._float(2.5, 30.0, 0.5, 1)
        self.spin_x1 = self._float(2.5, 40.0, 0.5, 1)
        self.spin_y0 = self._float(2.0, 30.0, 0.5, 1)
        self.spin_y1 = self._float(2.0, 40.0, 0.5, 1)
        self.spin_z0 = self._float(2.2, 12.0, 0.1, 1)
        self.spin_z1 = self._float(2.2, 15.0, 0.1, 1)
        self.spin_t0 = self._float(0.05, 3.0, 0.05, 2)
        self.spin_t1 = self._float(0.05, 6.0, 0.05, 2)
        self.spin_bins = self._int(1, 4, 1)
        self.spin_rep = self._int(1, 10, 1)
        room.addRow("X мин / макс, м:", self._pair(self.spin_x0, self.spin_x1))
        room.addRow("Y мин / макс, м:", self._pair(self.spin_y0, self.spin_y1))
        room.addRow("Z мин / макс, м:", self._pair(self.spin_z0, self.spin_z1))
        room.addRow("T60 мин / макс, с:", self._pair(self.spin_t0, self.spin_t1))
        room.addRow("Бинов на ось:", self.spin_bins)
        room.addRow("Реплик на ячейку:", self.spin_rep)
        self.motion_checks = {}
        motion_row = QtWidgets.QHBoxLayout()
        for key, label in MOTIONS:
            check = QtWidgets.QCheckBox(label)
            self.motion_checks[key] = check
            check.toggled.connect(self._on_motion_toggled)
            motion_row.addWidget(check)
        room.addRow("Движение:", self._wrap(motion_row))

        space = group("Пространство источника")
        self.spin_sectors = self._int(2, 24, 1)
        self.spin_d0 = self._float(0.3, 20.0, 0.1, 1)
        self.spin_d1 = self._float(0.3, 30.0, 0.1, 1)
        self.spin_e0 = self._float(-80.0, 0.0, 1.0, 0)
        self.spin_e1 = self._float(0.0, 85.0, 1.0, 0)
        self.spin_s0 = self._float(-10.0, 40.0, 1.0, 0)
        self.spin_s1 = self._float(0.0, 60.0, 1.0, 0)
        space.addRow("Секторов азимута:", self.spin_sectors)
        space.addRow("Дистанция мин / макс, м:", self._pair(self.spin_d0, self.spin_d1))
        space.addRow("Элевация мин / макс, град:", self._pair(self.spin_e0, self.spin_e1))
        space.addRow("SNR мин / макс, dB:", self._pair(self.spin_s0, self.spin_s1))

        split = group("Сплит по представителям")
        self.spin_train = self._float(0.4, 0.95, 0.05, 2)
        self.spin_val = self._float(0.0, 0.4, 0.05, 2)
        split.addRow("Train:", self.spin_train)
        split.addRow("Val:", self.spin_val)

        actions = QtWidgets.QVBoxLayout()
        self.btn_plan = QtWidgets.QPushButton("Сформировать план")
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
        self.warn_label.setStyleSheet("color: #8a4b00;")
        right.addWidget(self.warn_label)

        self.scenario_table = QtWidgets.QTableWidget()
        self.scenario_table.setColumnCount(5)
        self.scenario_table.setHorizontalHeaderLabels(
            ["Сценарий", "Масса", "Доля, %", "Пар", "Покрытие"])
        self.scenario_table.setMaximumHeight(220)
        self.scenario_table.horizontalHeader().setStretchLastSection(True)
        right.addWidget(self.scenario_table)

        scenario_buttons = QtWidgets.QHBoxLayout()
        self.btn_scn_add = QtWidgets.QPushButton("Добавить сценарий")
        self.btn_scn_del = QtWidgets.QPushButton("Удалить сценарий")
        self.btn_scn_balance = QtWidgets.QPushButton("Выровнять массы")
        self.btn_scn_regen = QtWidgets.QPushButton("Пересобрать из классов")
        for btn in (self.btn_scn_add, self.btn_scn_del, self.btn_scn_balance, self.btn_scn_regen):
            scenario_buttons.addWidget(btn)
        scenario_buttons.addStretch(1)
        right.addLayout(scenario_buttons)

        self.coverage_view = QtWidgets.QPlainTextEdit()
        self.coverage_view.setReadOnly(True)
        self.coverage_view.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.coverage_view.setMaximumHeight(190)
        right.addWidget(self.coverage_view)

        self.plan_table = QtWidgets.QTableWidget()
        self.plan_table.setColumnCount(8)
        self.plan_table.setHorizontalHeaderLabels(
            ["Сцена", "Сценарий", "Комната, м", "T60", "Движение", "Источники", "SNR", "Сплиты"])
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
        for spin in (self.spin_budget, self.spin_seed, self.spin_duration, self.spin_poly,
                     self.spin_overlap, self.spin_x0, self.spin_x1, self.spin_y0, self.spin_y1,
                     self.spin_z0, self.spin_z1, self.spin_t0, self.spin_t1, self.spin_bins,
                     self.spin_rep, self.spin_sectors, self.spin_d0, self.spin_d1,
                     self.spin_e0, self.spin_e1, self.spin_s0, self.spin_s1,
                     self.spin_train, self.spin_val):
            spin.valueChanged.connect(self._on_param_changed)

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
        self.spin_t0.setValue(float(room.t60_min))
        self.spin_t1.setValue(float(room.t60_max))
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
        self.spin_train.setValue(float(sp.split_train))
        self.spin_val.setValue(float(sp.split_val))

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
            mass.valueChanged.connect(
                lambda value, ident=scenario.id: self._on_mass_changed(ident, value))
            self.scenario_table.setCellWidget(row, 1, mass)
            share = QtWidgets.QTableWidgetItem("{:.1f}".format(scenario.mass / total * 100))
            share.setFlags(share.flags() & ~Qt.ItemIsEditable)
            self.scenario_table.setItem(row, 2, share)
            pools = [usable_representatives(project, c) for c in scenario.classes]
            if len(pools) == 1:
                total_pairs = len(pools[0])
            else:
                total_pairs = sum(len(a) * len(b)
                                  for i, a in enumerate(pools) for b in pools[i + 1:])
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
        parts = []
        if unmarked:
            parts.append("Без разметки и потому не участвуют в выборке: {}.".format(
                ", ".join(r.name for r in unmarked[:8])))
        if k and any(len(usable_representatives(project, c.id)) > n_max for c in leaves):
            parts.append("При бюджете {} полное покрытие пар возможно не более чем для {} "
                         "представителей на класс.".format(project.sampling.budget, n_max))
        self.warn_label.setText(" ".join(parts) if parts else
                                "Ячеек комнат: {}. Бюджет допускает до {} представителей на класс.".format(
                                    len(room_cells(project.room)), n_max))
        self.coverage_view.setPlainText(coverage_text(project.coverage))

        scenes = (project.plan or {}).get("scenes", [])
        self.plan_table.setRowCount(min(len(scenes), 300))
        for row, scene in enumerate(scenes[:300]):
            splits = ",".join(sorted({s["split"] for s in scene["sources"]}))
            values = [scene["id"], " + ".join(scene["classes"]),
                      "{:.1f} x {:.1f} x {:.1f}".format(*scene["room"]["dims"]),
                      "{:.2f}".format(scene["room"]["t60"]), scene["room"]["motion"],
                      str(len(scene["sources"])), "{:.0f}".format(scene["snr"]), splits]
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
        room.t60_min = min(float(self.spin_t0.value()), float(self.spin_t1.value()) - 0.05)
        room.t60_max = float(self.spin_t1.value())
        room.bins = int(self.spin_bins.value())
        room.replicates = int(self.spin_rep.value())
        sp.azimuth_sectors = int(self.spin_sectors.value())
        sp.distance_min = min(float(self.spin_d0.value()), float(self.spin_d1.value()) - 0.2)
        sp.distance_max = float(self.spin_d1.value())
        sp.elevation_min = min(float(self.spin_e0.value()), float(self.spin_e1.value()) - 1.0)
        sp.elevation_max = float(self.spin_e1.value())
        sp.snr_min = min(float(self.spin_s0.value()), float(self.spin_s1.value()) - 1.0)
        sp.snr_max = float(self.spin_s1.value())
        sp.split_train = float(self.spin_train.value())
        sp.split_val = float(self.spin_val.value())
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
            QtWidgets.QMessageBox.warning(self, "Уже есть", "Такой сценарий уже существует.")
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
            scenario.mass = 2.0 if len(scenario.classes) > 1 else 1.0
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
        rebuilt = [Scenario("s_" + uuid.uuid4().hex[:6], [cid], old.get(cid, 1.0)) for cid in leaves]
        for i in range(len(leaves)):
            for j in range(i + 1, len(leaves)):
                key = leaves[i] + "+" + leaves[j]
                rebuilt.append(Scenario("s_" + uuid.uuid4().hex[:6],
                                        [leaves[i], leaves[j]], old.get(key, 2.0)))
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
        lines = [
            "Сцена: {}".format(scene["id"]),
            "Комната: {} м, T60 {:.2f} с".format(
                " x ".join("{:.2f}".format(v) for v in scene["room"]["dims"]), scene["room"]["t60"]),
            "Ячейка: {}   Движение: {}   SNR: {:.0f} dB".format(
                scene["room"]["cell"], scene["room"]["motion"], scene["snr"]),
            "",
            "Источники:",
        ]
        for source in scene["sources"]:
            rep = self.controller.project.find_representative(source["representative_id"])
            lines.append(
                "  {} [{}] из записи {}  {:.2f} -> {:.2f} с   азимут {:.1f}  элевация {:.1f}  дист {:.2f} м  split {}".format(
                    rep.name if rep else source["representative_id"], source["class_id"],
                    source["recording_id"], source["onset"], source["offset"],
                    source["doa"]["azimuth"], source["doa"]["elevation"],
                    source["doa"]["distance"], source["split"]))
        view = QtWidgets.QPlainTextEdit()
        view.setReadOnly(True)
        view.setPlainText("\n".join(lines))
        view.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("Сцена " + scene["id"])
        dialog.resize(820, 420)
        layout = QtWidgets.QVBoxLayout(dialog)
        layout.addWidget(view)
        exec_dialog(dialog)

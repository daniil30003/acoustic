# -*- coding: utf-8 -*-
"""Редактор микрофонного массива: координаты, направление, привязка."""

from ..qt import QtWidgets, QtGui, Qt, QtCore, exec_dialog
from ..model.schema import MicArraySpec, new_id
from ..synth.arrays import FORWARD, presets, place_array, validate
from .ask import yes_no


class ArrayDialog(QtWidgets.QDialog):
    def __init__(self, controller, current_id="", parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle("Микрофонный массив")
        self.resize(560, 460)
        self._loading = False
        self.result_id = current_id

        layout = QtWidgets.QVBoxLayout(self)
        pick = QtWidgets.QHBoxLayout()
        pick.addWidget(QtWidgets.QLabel("Массив:"))
        self.combo = QtWidgets.QComboBox()
        pick.addWidget(self.combo, 1)
        self.btn_new = QtWidgets.QPushButton("Создать копию")
        self.btn_del = QtWidgets.QPushButton("Удалить")
        pick.addWidget(self.btn_new)
        pick.addWidget(self.btn_del)
        layout.addLayout(pick)

        self.name_edit = QtWidgets.QLineEdit()
        form = QtWidgets.QFormLayout()
        form.addRow("Название:", self.name_edit)

        self.dir_edits = []
        row = QtWidgets.QHBoxLayout()
        for axis in ("X", "Y", "Z"):
            spin = QtWidgets.QDoubleSpinBox()
            spin.setRange(-1.0, 1.0)
            spin.setDecimals(3)
            spin.setSingleStep(0.1)
            spin.setPrefix(axis + " ")
            row.addWidget(spin)
            self.dir_edits.append(spin)
        box = QtWidgets.QWidget()
        box.setLayout(row)
        form.addRow("Направление:", box)

        self.anchor_check = QtWidgets.QCheckBox("случайно в комнате (по сцене)")
        self.anchor_check.setChecked(True)
        form.addRow("Привязка:", self.anchor_check)
        self.anchor_edits = []
        row2 = QtWidgets.QHBoxLayout()
        for axis in ("X", "Y", "Z"):
            spin = QtWidgets.QDoubleSpinBox()
            spin.setRange(-100.0, 100.0)
            spin.setDecimals(3)
            spin.setPrefix(axis + " ")
            row2.addWidget(spin)
            self.anchor_edits.append(spin)
        box2 = QtWidgets.QWidget()
        box2.setLayout(row2)
        form.addRow("Точка, м:", box2)
        layout.addLayout(form)

        self.table = QtWidgets.QTableWidget()
        self.table.setColumnCount(3)
        self.table.setHorizontalHeaderLabels(["X, м", "Y, м", "Z, м"])
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 1)

        buttons = QtWidgets.QHBoxLayout()
        self.btn_add = QtWidgets.QPushButton("Добавить микрофон")
        self.btn_remove = QtWidgets.QPushButton("Убрать микрофон")
        buttons.addWidget(self.btn_add)
        buttons.addWidget(self.btn_remove)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self.hint = QtWidgets.QLabel("")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)

        close = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
        close.rejected.connect(self.reject)
        close.accepted.connect(self.accept)
        layout.addWidget(close)

        self.combo.currentIndexChanged.connect(self._load)
        self.btn_new.clicked.connect(self._duplicate)
        self.btn_del.clicked.connect(self._delete)
        self.btn_add.clicked.connect(self._add_row)
        self.btn_remove.clicked.connect(self._remove_row)
        self.name_edit.editingFinished.connect(self._save)
        self.anchor_check.toggled.connect(self._on_anchor)
        for spin in self.dir_edits + self.anchor_edits:
            spin.valueChanged.connect(self._save)
        self.table.itemChanged.connect(self._save)
        self._reload(current_id)
        self._on_anchor(self.anchor_check.isChecked())

    def _reload(self, select=""):
        self._loading = True
        self.combo.clear()
        for item in presets():
            self.combo.addItem(item["name"] + "  (готовый)", item["id"])
        for item in getattr(self.controller.project, "mic_arrays", []) or []:
            self.combo.addItem(item.name, item.id)
        index = self.combo.findData(select)
        self.combo.setCurrentIndex(max(0, index))
        self._loading = False
        self._load()

    def _current(self):
        ident = self.combo.currentData()
        for item in getattr(self.controller.project, "mic_arrays", []) or []:
            if item.id == ident:
                return item, True
        for item in presets():
            if item["id"] == ident:
                return item, False
        return presets()[0], False

    def _load(self, *_):
        self._loading = True
        spec, owned = self._current()
        self.result_id = self.combo.currentData() or "tetra4"
        if owned:
            self.name_edit.setText(spec.name)
            positions = spec.positions
            direction = spec.direction or list(FORWARD)
            anchor = spec.anchor or []
        else:
            self.name_edit.setText(spec["name"])
            positions = spec["positions"]
            direction = list(FORWARD)
            anchor = []
        self.name_edit.setEnabled(owned)
        self.btn_del.setEnabled(owned)
        for spin, value in zip(self.dir_edits, direction):
            spin.setValue(float(value))
            spin.setEnabled(True)
        self.anchor_check.setChecked(not anchor)
        self.anchor_check.setEnabled(True)
        for spin, value in zip(self.anchor_edits, anchor or [0.0, 0.0, 0.0]):
            spin.setValue(float(value))
        self.table.setRowCount(len(positions))
        for row, point in enumerate(positions):
            for col in range(3):
                item = QtWidgets.QTableWidgetItem("{:.4f}".format(float(point[col])))
                if not owned:
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                self.table.setItem(row, col, item)
        self.btn_add.setEnabled(owned)
        self.btn_remove.setEnabled(owned)
        self._loading = False
        self._preview()

    def _on_anchor(self, centered):
        for spin in self.anchor_edits:
            spin.setEnabled(not centered)
        self._save()

    def _positions(self):
        out = []
        for row in range(self.table.rowCount()):
            point = []
            for col in range(3):
                item = self.table.item(row, col)
                text = (item.text() if item else "").strip().replace(",", ".")
                try:
                    value = float(text) if text else 0.0
                except ValueError:
                    raise ValueError("строка {}, столбец {}: не число ({!r})".format(
                        row + 1, col + 1, item.text() if item else ""))
                point.append(value)
            out.append(point)
        return out

    def _preview(self):
        try:
            positions = self._positions()
        except ValueError as exc:
            self.hint.setText("Ошибка: " + str(exc))
            return
        direction = [s.value() for s in self.dir_edits]
        error = validate(positions, direction)
        if error:
            self.hint.setText("Ошибка: " + error)
            return
        anchor = ([0.0, 0.0, 0.0] if self.anchor_check.isChecked()
                  else [s.value() for s in self.anchor_edits])
        world = place_array(positions, anchor, direction)
        self.hint.setText("Микрофонов: {}. Первый: {:.3f}, {:.3f}, {:.3f} м".format(
            len(world), *world[0]))

    def _adopt(self):
        """Пресет становится рабочей копией при первой правке размещения."""
        spec, owned = self._current()
        if owned:
            return spec
        item = MicArraySpec(new_id("arr"), spec["name"] + " (настроенный)",
                            [list(p) for p in spec["positions"]],
                            list(FORWARD), [])
        self.controller.project.mic_arrays.append(item)
        self.result_id = item.id
        self._loading = True
        self.combo.clear()
        for p in presets():
            self.combo.addItem(p["name"] + "  (готовый)", p["id"])
        for m in self.controller.project.mic_arrays:
            self.combo.addItem(m.name, m.id)
        self.combo.setCurrentIndex(max(0, self.combo.findData(item.id)))
        self._loading = False
        self.name_edit.setEnabled(True)
        return item

    def _save(self, *_):
        if self._loading:
            return
        spec, owned = self._current()
        if not owned:
            spec = self._adopt()
            owned = True
        try:
            positions = self._positions()
        except ValueError as exc:
            self.hint.setText("Ошибка: " + str(exc))
            return
        error = validate(positions, [s.value() for s in self.dir_edits])
        if error:
            self.hint.setText("Ошибка: " + error)
            return
        spec.name = self.name_edit.text().strip() or spec.name
        spec.positions = positions
        spec.direction = [s.value() for s in self.dir_edits]
        spec.anchor = ([] if self.anchor_check.isChecked()
                       else [s.value() for s in self.anchor_edits])
        sp = self.controller.project.sampling
        if spec.anchor:
            sp.mic_placement = "manual"
            sp.mic_anchor = [float(v) for v in spec.anchor]
        else:
            sp.mic_placement = "random"
            sp.mic_anchor = []
        self.controller.touch(clear_plan=False)
        self._preview()

    def _duplicate(self):
        spec, owned = self._current()
        if owned:
            positions = [list(p) for p in spec.positions]
            direction = list(spec.direction or FORWARD)
            anchor = list(spec.anchor or [])
            name = spec.name
        else:
            positions = [list(p) for p in spec["positions"]]
            direction = list(FORWARD)
            anchor = []
            name = spec["name"]
        item = MicArraySpec(new_id("arr"), name + " (копия)",
                            positions, direction, anchor)
        self.controller.project.mic_arrays.append(item)
        self.controller.touch(clear_plan=False)
        self.result_id = item.id
        self._reload(item.id)

    def _delete(self):
        spec, owned = self._current()
        if not owned:
            return
        if not yes_no(self, "Удаление массива",
                      "Удалить массив «{}»?\n\nОтменить удаление будет нельзя.".format(spec.name)):
            return
        self.controller.project.mic_arrays = [
            a for a in self.controller.project.mic_arrays if a.id != spec.id]
        self.controller.touch(clear_plan=False)
        self._reload("tetra4")
        self.result_id = self.combo.currentData() or "tetra4"

    def _add_row(self):
        row = self.table.rowCount()
        self.table.insertRow(row)
        for col in range(3):
            self.table.setItem(row, col, QtWidgets.QTableWidgetItem("0.0000"))
        self._save()

    def _remove_row(self):
        row = self.table.currentRow()
        if row >= 0 and self.table.rowCount() > 2:
            self.table.removeRow(row)
            self._save()

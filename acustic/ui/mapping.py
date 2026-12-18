# -*- coding: utf-8 -*-
"""
Диалог сопоставления меток.

Одна строка на незнакомую метку. Класс можно выбрать существующий, создать
прямо здесь (в том числе общий для нескольких меток, например animals для
dog и cat) или оставить представителя без класса.
"""

from ..qt import QtWidgets, QtGui, Qt
from ..model.naming import slugify

NEW_CLASS = "__new__"


class NewClassDialog(QtWidgets.QDialog):
    def __init__(self, controller, suggested="", parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle("Новая группа")
        self.resize(420, 150)
        layout = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        self.name_edit = QtWidgets.QLineEdit(suggested)
        self.parent_combo = QtWidgets.QComboBox()
        self.parent_combo.addItem("(без родителя)", "")
        for cid, path in (controller.class_items() if controller.is_open else []):
            self.parent_combo.addItem(path, cid)
        form.addRow("Название:", self.name_edit)
        form.addRow("Внутри группы:", self.parent_combo)
        layout.addLayout(form)
        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.name_edit.setFocus()

    def _validate(self):
        if not self.name_edit.text().strip():
            QtWidgets.QMessageBox.warning(self, "Ошибка", "Название не может быть пустым")
            return
        self.accept()

    def values(self):
        return self.name_edit.text().strip(), self.parent_combo.currentData() or ""


def _exec(dialog):
    return dialog.exec() if hasattr(dialog, "exec") else dialog.exec_()


class MappingDialog(QtWidgets.QDialog):
    def __init__(self, controller, pending, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.pending = list(pending)
        self._combos = {}
        self._created = []
        self.setWindowTitle("Новые метки в разметке")
        self.resize(820, 460)

        layout = QtWidgets.QVBoxLayout(self)
        intro = QtWidgets.QLabel(
            "В CSV встретились метки, которых нет среди классов. "
            "Укажите класс (метку) и, при желании, группу. Группу можно создать здесь — "
            "например, Animals для Dog и Cat — и назначить её сразу нескольким строкам. "
            "Ответ запомнится: следующие файлы с той же меткой импортируются без вопросов.")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        tools = QtWidgets.QHBoxLayout()
        self.btn_new_class = QtWidgets.QPushButton("Создать группу…")
        tools.addWidget(self.btn_new_class)
        tools.addWidget(QtWidgets.QLabel("Группа для выделенных строк:"))
        self.bulk_combo = QtWidgets.QComboBox()
        self.bulk_combo.setMinimumWidth(220)
        tools.addWidget(self.bulk_combo)
        self.btn_bulk = QtWidgets.QPushButton("Назначить выделенным")
        tools.addWidget(self.btn_bulk)
        tools.addStretch(1)
        layout.addLayout(tools)

        self.table = QtWidgets.QTableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["Метка из CSV", "Интервалов", "Класс (метка)", "Группа"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.table.setRowCount(len(self.pending))

        for row, item in enumerate(self.pending):
            label = item["label"]
            cell = QtWidgets.QTableWidgetItem(label)
            cell.setFlags(cell.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(row, 0, cell)

            count = QtWidgets.QTableWidgetItem(str(item.get("count", 0)))
            count.setFlags(count.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(row, 1, count)

            self.table.setItem(row, 2, QtWidgets.QTableWidgetItem(label))
            self.table.setCellWidget(row, 3, QtWidgets.QComboBox())

        self._rebuild_combos()
        for row, item in enumerate(self.pending):
            suggested = item.get("suggested_class") or ""
            combo = self.table.cellWidget(row, 3)
            index = combo.findData(suggested) if suggested else 0
            combo.setCurrentIndex(max(0, index))

        self.table.resizeColumnsToContents()
        self.table.setColumnWidth(2, 200)
        self.table.setColumnWidth(3, 260)
        layout.addWidget(self.table, 1)

        self.remember = QtWidgets.QCheckBox("Запомнить сопоставление для следующих файлов")
        self.remember.setChecked(True)
        layout.addWidget(self.remember)

        buttons = QtWidgets.QHBoxLayout()
        self.btn_apply = QtWidgets.QPushButton("Применить")
        self.btn_skip = QtWidgets.QPushButton("Пропустить")
        buttons.addStretch(1)
        buttons.addWidget(self.btn_skip)
        buttons.addWidget(self.btn_apply)
        layout.addLayout(buttons)

        self.btn_new_class.clicked.connect(self.create_class)
        self.btn_bulk.clicked.connect(self.assign_bulk)
        self.btn_apply.clicked.connect(self.accept)
        self.btn_skip.clicked.connect(self.reject)

    # ---------- классы ----------

    def _class_items(self):
        return self.controller.class_items() if self.controller.is_open else []

    def _fill_combo(self, combo, selected=None):
        current = selected if selected is not None else combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("Без группы", "")
        for cid, path in self._class_items():
            combo.addItem(path, cid)
        combo.addItem("＋ Создать группу по имени метки", NEW_CLASS)
        index = combo.findData(current)
        combo.setCurrentIndex(index if index >= 0 else 0)
        combo.blockSignals(False)

    def _rebuild_combos(self):
        self._fill_combo(self.bulk_combo)
        for row, item in enumerate(self.pending):
            combo = self.table.cellWidget(row, 3)
            self._combos[item["label"]] = combo
            self._fill_combo(combo)

    def create_class(self):
        row = self.table.currentRow()
        suggested = self.pending[row]["label"] if 0 <= row < len(self.pending) else ""
        dialog = NewClassDialog(self.controller, suggested, self)
        if _exec(dialog) != QtWidgets.QDialog.Accepted:
            return
        name, parent_id = dialog.values()
        existing = {c.id for c in self.controller.project.classes}
        class_id = slugify(name, existing, fallback="class")
        try:
            self.controller.add_class(class_id, name, parent_id)
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка", str(exc))
            return
        self._created.append(class_id)
        self._rebuild_combos()
        self._fill_combo(self.bulk_combo, class_id)
        rows = self._target_rows()
        for index in rows:
            self._fill_combo(self.table.cellWidget(index, 3), class_id)

    def _target_rows(self):
        rows = sorted({index.row() for index in self.table.selectedIndexes()})
        if rows:
            return rows
        current = self.table.currentRow()
        return [current] if current >= 0 else list(range(len(self.pending)))

    def assign_bulk(self):
        value = self.bulk_combo.currentData()
        for row in self._target_rows():
            self._fill_combo(self.table.cellWidget(row, 3), value)

    def _cleanup_created(self):
        if not self._created or not self.controller.is_open:
            return
        project = self.controller.project
        used = {r.class_id for r in project.representatives}
        used |= {c.parent for c in project.classes if c.parent}
        removable = [cid for cid in self._created if cid not in used]
        if removable:
            project.classes = [c for c in project.classes if c.id not in set(removable)]
            self.controller.save()

    def reject(self):
        self._cleanup_created()
        super().reject()

    # ---------- результат ----------

    def results(self):
        out = []
        for row, item in enumerate(self.pending):
            label = item["label"]
            name_item = self.table.item(row, 2)
            rep_name = (name_item.text().strip() if name_item else label) or label
            combo = self.table.cellWidget(row, 3)
            value = combo.currentData() if combo else ""
            out.append({
                "label": label,
                "rep_name": rep_name,
                "class_id": "" if value == NEW_CLASS else (value or ""),
                "new_class_name": label if value == NEW_CLASS else "",
            })
        return out

    def remember_mapping(self):
        return self.remember.isChecked()

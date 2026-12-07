# -*- coding: utf-8 -*-
"""Вкладка «Представители»: каталог представителей классов."""

from ..qt import QtWidgets, Qt, exec_dialog


class RepresentativeDialog(QtWidgets.QDialog):
    def __init__(self, controller, rep=None, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.rep = rep
        self.setWindowTitle("Изменить представителя" if rep else "Новый представитель")
        self.resize(460, 260)
        layout = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()

        self.name_edit = QtWidgets.QLineEdit(rep.name if rep else "")
        self.class_combo = QtWidgets.QComboBox()
        for cid, path in controller.class_items():
            self.class_combo.addItem(path, cid)
        if rep:
            idx = self.class_combo.findData(rep.class_id)
            if idx >= 0:
                self.class_combo.setCurrentIndex(idx)
        self.weight_spin = QtWidgets.QDoubleSpinBox()
        self.weight_spin.setRange(0.0, 1000.0)
        self.weight_spin.setDecimals(3)
        self.weight_spin.setValue(rep.weight if rep else 1.0)
        self.gain_spin = QtWidgets.QDoubleSpinBox()
        self.gain_spin.setRange(-120.0, 120.0)
        self.gain_spin.setDecimals(2)
        self.gain_spin.setValue(rep.gain_db if rep else 0.0)
        self.license_edit = QtWidgets.QLineEdit(rep.license if rep else "")
        self.note_edit = QtWidgets.QPlainTextEdit(rep.note if rep else "")
        self.note_edit.setFixedHeight(60)

        form.addRow("Название:", self.name_edit)
        form.addRow("Класс:", self.class_combo)
        form.addRow("Вес:", self.weight_spin)
        form.addRow("Усиление, dB:", self.gain_spin)
        form.addRow("Лицензия:", self.license_edit)
        form.addRow("Заметка:", self.note_edit)
        layout.addLayout(form)

        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _validate(self):
        if not self.name_edit.text().strip():
            QtWidgets.QMessageBox.warning(self, "Ошибка", "Название не может быть пустым")
            return
        self.accept()

    def values(self):
        return {
            "name": self.name_edit.text().strip(),
            "class_id": self.class_combo.currentData() or "unassigned",
            "weight": self.weight_spin.value(),
            "gain_db": self.gain_spin.value(),
            "license": self.license_edit.text().strip(),
            "note": self.note_edit.toPlainText().strip(),
        }


class RepresentativesTab(QtWidgets.QWidget):
    COLUMNS = ["ID", "Название", "Класс", "Вес", "Gain, dB", "Разметок", "Лицензия", "Заметка"]

    def __init__(self, controller, changed_callback, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.changed_callback = changed_callback
        self._build_ui()
        self.refresh()

    def _build_ui(self):
        layout = QtWidgets.QVBoxLayout(self)
        toolbar = QtWidgets.QHBoxLayout()
        self.btn_add = QtWidgets.QPushButton("Добавить")
        self.btn_edit = QtWidgets.QPushButton("Изменить")
        self.btn_assign = QtWidgets.QPushButton("Назначить класс")
        self.btn_delete = QtWidgets.QPushButton("Удалить")
        for btn in (self.btn_add, self.btn_edit, self.btn_assign, self.btn_delete):
            toolbar.addWidget(btn)
        toolbar.addStretch(1)
        layout.addLayout(toolbar)

        filters = QtWidgets.QHBoxLayout()
        self.search_edit = QtWidgets.QLineEdit()
        self.search_edit.setPlaceholderText("Поиск по названию, ID, заметке…")
        self.class_filter = QtWidgets.QComboBox()
        self.class_filter.setMinimumWidth(240)
        filters.addWidget(self.search_edit, 1)
        filters.addWidget(QtWidgets.QLabel("Класс:"))
        filters.addWidget(self.class_filter)
        layout.addLayout(filters)

        self.table = QtWidgets.QTableWidget()
        self.table.setColumnCount(len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 1)

        self.hint = QtWidgets.QLabel("")
        layout.addWidget(self.hint)

        self.btn_add.clicked.connect(self.add)
        self.btn_edit.clicked.connect(self.edit_selected)
        self.btn_assign.clicked.connect(self.assign_class)
        self.btn_delete.clicked.connect(self.delete_selected)
        self.search_edit.textChanged.connect(lambda *_: self.refresh())
        self.class_filter.currentIndexChanged.connect(lambda *_: self.refresh())
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.table.itemDoubleClicked.connect(lambda *_: self.edit_selected())

    def _selected_ids(self):
        ids = []
        for item in self.table.selectedItems():
            if item.column() == 0:
                value = item.data(Qt.UserRole)
                if value and value not in ids:
                    ids.append(value)
        return ids

    def _update_buttons(self):
        opened = self.controller.is_open
        selected = bool(self._selected_ids())
        self.btn_add.setEnabled(opened)
        self.btn_edit.setEnabled(opened and selected)
        self.btn_assign.setEnabled(opened and selected)
        self.btn_delete.setEnabled(opened and selected)

    def refresh(self):
        self._reload_filter()
        self.table.setRowCount(0)
        if not self.controller.is_open:
            self.hint.setText("Проект не открыт.")
            self._update_buttons()
            return
        project = self.controller.project
        query = self.search_edit.text().strip().lower()
        class_filter = self.class_filter.currentData() or ""
        allowed = set(project.descendants(class_filter)) if class_filter else None
        marked = {}
        for m in project.markings:
            marked[m.representative_id] = marked.get(m.representative_id, 0) + 1

        rows = []
        for rep in project.representatives:
            if allowed is not None and rep.class_id not in allowed:
                continue
            if query and query not in " ".join(
                    [rep.id, rep.name, rep.class_id, rep.license, rep.note]).lower():
                continue
            rows.append(rep)

        self.table.setRowCount(len(rows))
        for row, rep in enumerate(rows):
            cls = project.find_class(rep.class_id)
            values = [rep.id, rep.name, cls.name if cls else rep.class_id,
                      "{:.3f}".format(rep.weight), "{:.2f}".format(rep.gain_db),
                      str(marked.get(rep.id, 0)), rep.license, rep.note]
            for col, value in enumerate(values):
                item = QtWidgets.QTableWidgetItem(str(value))
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                if col == 0:
                    item.setData(Qt.UserRole, rep.id)
                self.table.setItem(row, col, item)
        self.table.resizeColumnsToContents()
        without = [r for r in project.representatives
                   if r.id not in project.representative_ids_with_markings()]
        self.hint.setText(
            "Представителей: {} из {}. Без разметки: {} — они не попадут в выборку, "
            "пока не получат ни одной отметки на записи.".format(
                len(rows), len(project.representatives), len(without)))
        self._update_buttons()

    def _reload_filter(self):
        current = self.class_filter.currentData()
        self.class_filter.blockSignals(True)
        self.class_filter.clear()
        self.class_filter.addItem("Все классы", "")
        if self.controller.is_open:
            for cid, path in self.controller.class_items():
                self.class_filter.addItem(path, cid)
        idx = self.class_filter.findData(current)
        if idx >= 0:
            self.class_filter.setCurrentIndex(idx)
        self.class_filter.blockSignals(False)

    def add(self):
        if not self.controller.is_open:
            return
        dlg = RepresentativeDialog(self.controller, None, self)
        if exec_dialog(dlg) != QtWidgets.QDialog.Accepted:
            return
        try:
            self.controller.add_representative(**dlg.values())
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка", str(exc))
            return
        self.changed_callback()

    def edit_selected(self):
        ids = self._selected_ids()
        if not ids:
            return
        rep = self.controller.project.find_representative(ids[0])
        if rep is None:
            return
        dlg = RepresentativeDialog(self.controller, rep, self)
        if exec_dialog(dlg) != QtWidgets.QDialog.Accepted:
            return
        try:
            self.controller.update_representative(rep.id, **dlg.values())
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка", str(exc))
            return
        self.changed_callback()

    def assign_class(self):
        ids = self._selected_ids()
        if not ids:
            return
        items = self.controller.class_items()
        labels = [path for _, path in items]
        label, ok = QtWidgets.QInputDialog.getItem(self, "Назначить класс", "Класс:", labels, 0, False)
        if not ok:
            return
        class_id = items[labels.index(label)][0]
        for rid in ids:
            self.controller.update_representative(rid, class_id=class_id)
        self.changed_callback()

    def delete_selected(self):
        ids = self._selected_ids()
        if not ids:
            return
        markings = sum(len(self.controller.project.markings_of_representative(i)) for i in ids)
        answer = QtWidgets.QMessageBox.question(
            self, "Удаление представителей",
            "Удалить представителей: {}?\nИх разметка ({} отметок) также будет удалена.".format(
                len(ids), markings),
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No)
        if answer != QtWidgets.QMessageBox.Yes:
            return
        self.controller.delete_representatives(ids)
        self.changed_callback()

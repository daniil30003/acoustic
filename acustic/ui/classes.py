# -*- coding: utf-8 -*-
"""Вкладка «Классы»."""

from ..qt import QtWidgets, Qt, exec_dialog

_TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "h", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu",
    "я": "ya",
}


def _slugify(text):
    import re
    out = []
    for ch in str(text).lower():
        out.append(_TRANSLIT.get(ch, ch))
    slug = re.sub(r"[^a-z0-9_\-]+", "_", "".join(out)).strip("_")
    return slug or "class"


class ClassDialog(QtWidgets.QDialog):
    def __init__(self, project, parent=None, node=None, fixed_parent=None):
        super().__init__(parent)
        self.project = project
        self.node = node
        self.setWindowTitle("Изменить класс" if node else "Новый класс")
        self.resize(460, 220)

        layout = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()

        self.id_edit = QtWidgets.QLineEdit()
        self.name_edit = QtWidgets.QLineEdit()
        self.aliases_edit = QtWidgets.QLineEdit()
        self.parent_combo = QtWidgets.QComboBox()
        self.parent_combo.addItem("(корневой класс)", "")
        self._id_touched = False
        if node is None:
            self.name_edit.textChanged.connect(self._autofill_id)
            self.id_edit.textEdited.connect(lambda *_: self._mark_id_touched())

        excluded = set()
        if node is not None:
            excluded = set(project.descendants(node.id))
        for c in project.classes:
            if c.id in excluded:
                continue
            self.parent_combo.addItem(project.class_path(c.id), c.id)

        if node is not None:
            self.id_edit.setText(node.id)
            self.id_edit.setEnabled(False)
            self.name_edit.setText(node.name)
            self.aliases_edit.setText(node.aliases)
            idx = self.parent_combo.findData(node.parent or "")
            if idx >= 0:
                self.parent_combo.setCurrentIndex(idx)
        elif fixed_parent:
            idx = self.parent_combo.findData(fixed_parent)
            if idx >= 0:
                self.parent_combo.setCurrentIndex(idx)

        form.addRow("ID:", self.id_edit)
        form.addRow("Название:", self.name_edit)
        form.addRow("Родитель:", self.parent_combo)
        form.addRow("Алиасы через ;:", self.aliases_edit)
        layout.addLayout(form)

        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _validate(self):
        cid = self.id_edit.text().strip()
        name = self.name_edit.text().strip()
        if not cid:
            QtWidgets.QMessageBox.warning(self, "Ошибка", "ID класса не может быть пустым")
            return
        if not name:
            QtWidgets.QMessageBox.warning(self, "Ошибка", "Название класса не может быть пустым")
            return
        if self.node is None and self.project.find_class(cid) is not None:
            QtWidgets.QMessageBox.warning(self, "Ошибка", "Класс с таким ID уже существует")
            return
        self.accept()

    def _mark_id_touched(self):
        self._id_touched = True

    def _autofill_id(self, text):
        if self.node is not None or self._id_touched:
            return
        self.id_edit.setText(_slugify(text))

    def values(self):
        return {
            "class_id": self.id_edit.text().strip(),
            "name": self.name_edit.text().strip(),
            "parent": self.parent_combo.currentData() or "",
            "aliases": self.aliases_edit.text().strip(),
        }


class ClassesTab(QtWidgets.QWidget):
    def __init__(self, controller, changed_callback, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.changed_callback = changed_callback

        layout = QtWidgets.QVBoxLayout(self)

        toolbar = QtWidgets.QHBoxLayout()
        self.btn_add_root = QtWidgets.QPushButton("Добавить корневой")
        self.btn_add_child = QtWidgets.QPushButton("Добавить дочерний")
        self.btn_edit = QtWidgets.QPushButton("Изменить")
        self.btn_delete = QtWidgets.QPushButton("Удалить")
        self.btn_refresh = QtWidgets.QPushButton("Обновить")
        for btn in (self.btn_add_root, self.btn_add_child, self.btn_edit,
                    self.btn_delete, self.btn_refresh):
            toolbar.addWidget(btn)
        toolbar.addStretch(1)
        layout.addLayout(toolbar)

        self.tree = QtWidgets.QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["Класс", "ID", "Алиасы", "Представителей"])
        self.tree.setRootIsDecorated(True)
        self.tree.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        layout.addWidget(self.tree, 1)

        self.hint = QtWidgets.QLabel("Откройте или создайте проект.")
        layout.addWidget(self.hint)

        self.btn_add_root.clicked.connect(self.add_root)
        self.btn_add_child.clicked.connect(self.add_child)
        self.btn_edit.clicked.connect(self.edit_selected)
        self.btn_delete.clicked.connect(self.delete_selected)
        self.btn_refresh.clicked.connect(self.refresh)
        self.tree.itemSelectionChanged.connect(self._update_buttons)
        self.tree.itemDoubleClicked.connect(lambda *_: self.edit_selected())

        self.refresh()

    def _selected_id(self):
        item = self.tree.currentItem()
        if item is None:
            return None
        return item.data(0, Qt.UserRole)

    def _update_buttons(self):
        opened = self.controller.is_open
        selected = self._selected_id() is not None
        self.btn_add_root.setEnabled(opened)
        self.btn_add_child.setEnabled(opened and selected)
        self.btn_edit.setEnabled(opened and selected)
        self.btn_delete.setEnabled(opened and selected)

    def refresh(self):
        self.tree.clear()
        if not self.controller.is_open:
            self.hint.setText("Проект не открыт.")
            self._update_buttons()
            return

        project = self.controller.project

        def add_nodes(parent_id, parent_item):
            for node in project.children(parent_id):
                item = QtWidgets.QTreeWidgetItem(parent_item)
                item.setText(0, node.name)
                item.setText(1, node.id)
                item.setText(2, node.aliases)
                item.setText(3, str(len(project.representatives_of(node.id))))
                item.setData(0, Qt.UserRole, node.id)
                add_nodes(node.id, item)

        add_nodes("", self.tree)
        self.tree.expandAll()
        for col in range(3):
            self.tree.resizeColumnToContents(col)
        self.hint.setText("Классов: {}. Листовые классы используются в сценариях выборки.".format(
            len(project.classes)))
        self._update_buttons()

    def add_root(self):
        self._add_class(None)

    def add_child(self):
        parent = self._selected_id()
        if parent:
            self._add_class(parent)

    def _add_class(self, parent):
        if not self.controller.is_open:
            return
        dlg = ClassDialog(self.controller.project, self, fixed_parent=parent)
        if exec_dialog(dlg) != QtWidgets.QDialog.Accepted:
            return
        v = dlg.values()
        try:
            self.controller.add_class(v["class_id"], v["name"], v["parent"], v["aliases"])
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка", str(exc))
            return
        self.changed_callback()

    def edit_selected(self):
        cid = self._selected_id()
        if not cid:
            return
        node = self.controller.project.find_class(cid)
        if node is None:
            return
        dlg = ClassDialog(self.controller.project, self, node=node)
        if exec_dialog(dlg) != QtWidgets.QDialog.Accepted:
            return
        v = dlg.values()
        try:
            self.controller.update_class(cid, name=v["name"], parent=v["parent"], aliases=v["aliases"])
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка", str(exc))
            return
        self.changed_callback()

    def delete_selected(self):
        cid = self._selected_id()
        if not cid:
            return
        node = self.controller.project.find_class(cid)
        if node is None:
            return
        descendants = self.controller.project.descendants(cid)
        reps = self.controller.project.representatives_of(cid)
        markings = sum(len(self.controller.project.markings_of_representative(r.id))
                       for r in reps)
        text = (
            "Удалить класс «{}» и его поддерево?\n\n"
            "Узлов будет удалено: {}\n"
            "Представителей будет переведено в «Без класса»: {}\n"
            "Их разметки будет удалено: {}\n\n"
            "Сценарии с этими классами будут удалены."
        ).format(node.name, len(descendants), len(reps), markings)
        answer = QtWidgets.QMessageBox.question(
            self, "Удаление класса", text,
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No)
        if answer != QtWidgets.QMessageBox.Yes:
            return
        try:
            self.controller.delete_class(cid)
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка", str(exc))
            return
        self.changed_callback()

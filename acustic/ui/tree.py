# -*- coding: utf-8 -*-
"""Единое дерево классов и представителей. Минимум полей: только имя."""

from ..qt import QtWidgets, QtGui, Qt

PALETTE = ["#1f6feb", "#c2410c", "#15803d", "#7c3aed",
           "#b91c1c", "#0e7490", "#a16207", "#be185d"]


def _color_for(class_id):
    from .theme import class_color
    return class_color(class_id)


class TreeTab(QtWidgets.QWidget):
    def __init__(self, controller, changed_callback, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.changed_callback = changed_callback
        self._build_ui()
        self.refresh()

    # ---------- интерфейс ----------

    def _build_ui(self):
        layout = QtWidgets.QVBoxLayout(self)

        bar = QtWidgets.QHBoxLayout()
        self.btn_add_class = QtWidgets.QPushButton("Добавить класс")
        self.btn_add_rep = QtWidgets.QPushButton("Добавить представителя")
        self.btn_rename = QtWidgets.QPushButton("Переименовать")
        self.btn_delete = QtWidgets.QPushButton("Удалить")
        for btn in (self.btn_add_class, self.btn_add_rep, self.btn_rename, self.btn_delete):
            bar.addWidget(btn)
        bar.addStretch(1)
        layout.addLayout(bar)

        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderLabels(["Название"])
        self.tree.setRootIsDecorated(True)
        self.tree.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        layout.addWidget(self.tree, 1)

        self.hint = QtWidgets.QLabel("")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)

        self.btn_add_class.clicked.connect(self.add_class)
        self.btn_add_rep.clicked.connect(self.add_representative)
        self.btn_rename.clicked.connect(self.rename_selected)
        self.btn_delete.clicked.connect(self.delete_selected)
        self.tree.itemSelectionChanged.connect(self._update_buttons)
        self.tree.itemDoubleClicked.connect(lambda *_: self.rename_selected())
        self.tree.customContextMenuRequested.connect(self._context_menu)
        from .theme import NOTIFIER
        NOTIFIER.changed.connect(lambda *_: self.refresh())

    def _context_menu(self, point):
        menu = QtWidgets.QMenu(self)
        menu.addAction("Добавить класс", self.add_class)
        menu.addAction("Добавить представителя", self.add_representative)
        menu.addSeparator()
        menu.addAction("Переименовать", self.rename_selected)
        menu.addAction("Назначить класс…", self.assign_class)
        menu.addAction("Удалить", self.delete_selected)
        menu.exec_(self.tree.viewport().mapToGlobal(point))

    # ---------- данные ----------

    def _selected(self):
        item = self.tree.currentItem()
        if item is None:
            return None
        return item.data(0, Qt.UserRole)

    def _class_context(self):
        """Класс, внутри которого создаём новый узел."""
        if not self.controller.is_open:
            return ""
        selected = self._selected()
        if selected is None:
            return ""
        kind, identifier = selected
        if kind == "class":
            return identifier
        rep = self.controller.project.find_representative(identifier)
        return rep.class_id if rep else ""

    def refresh(self):
        self.tree.clear()
        if not self.controller.is_open:
            self.hint.setText("Проект не открыт.")
            self._update_buttons()
            return

        project = self.controller.project

        def add_class(node, parent_item):
            item = QtWidgets.QTreeWidgetItem(parent_item) if parent_item is not None \
                else QtWidgets.QTreeWidgetItem(self.tree)
            item.setText(0, node.name)
            item.setData(0, Qt.UserRole, ("class", node.id))
            root_id = node.id
            probe = node
            guard = 0
            while probe.parent and guard < 32:
                parent_node = project.find_class(probe.parent)
                if parent_node is None:
                    break
                probe = parent_node
                root_id = probe.id
                guard += 1
            color = QtGui.QColor(_color_for(root_id))
            item.setForeground(0, QtGui.QBrush(color))
            font = item.font(0)
            font.setBold(True)
            item.setFont(0, font)

            for child in project.children(node.id):
                add_class(child, item)
            reps = [r for r in project.representatives if r.class_id == node.id]
            for rep in sorted(reps, key=lambda r: r.name.lower()):
                rep_item = QtWidgets.QTreeWidgetItem(item)
                rep_item.setText(0, rep.name)
                rep_item.setData(0, Qt.UserRole, ("rep", rep.id))
                rep_item.setForeground(0, QtGui.QBrush(color.lighter(115)))

        for root in project.children(""):
            add_class(root, None)

        orphans = [r for r in project.representatives if not r.class_id]
        if orphans:
            group = QtWidgets.QTreeWidgetItem(self.tree)
            group.setText(0, "Без класса")
            group.setData(0, Qt.UserRole, ("unassigned", ""))
            group.setForeground(0, QtGui.QBrush(QtGui.QColor("#6b7280")))
            for rep in sorted(orphans, key=lambda r: r.name.lower()):
                item = QtWidgets.QTreeWidgetItem(group)
                item.setText(0, rep.name)
                item.setData(0, Qt.UserRole, ("rep", rep.id))

        self.tree.expandAll()
        self.hint.setText("Классов: {}   ·   Представителей: {}.   "
                          "Листья дерева — представители: их выбирают при разметке.".format(
                              len(project.classes), len(project.representatives)))
        self._update_buttons()

    def _update_buttons(self):
        opened = self.controller.is_open
        selected = self._selected() is not None
        self.btn_add_class.setEnabled(opened)
        self.btn_add_rep.setEnabled(opened and bool(self._class_context()))
        self.btn_rename.setEnabled(opened and selected)
        self.btn_delete.setEnabled(opened and selected)

    # ---------- действия ----------

    def _slug(self, name, existing):
        from ..model.naming import slugify
        return slugify(name, existing, fallback="node")

    def add_class(self):
        if not self.controller.is_open:
            return
        parent = self._class_context()
        project = self.controller.project
        title = "Новый класс"
        label = "Название класса:"
        if parent:
            node = project.find_class(parent)
            label = "Название класса внутри «{}»:".format(node.name if node else parent)
        name, ok = QtWidgets.QInputDialog.getText(self, title, label)
        if not ok or not name.strip():
            return
        existing = {c.id for c in project.classes}
        class_id = self._slug(name.strip(), existing)
        try:
            self.controller.add_class(class_id, name.strip(), parent)
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка", str(exc))
            return
        self.changed_callback()

    def add_representative(self):
        if not self.controller.is_open:
            return
        parent = self._class_context()
        if not parent:
            QtWidgets.QMessageBox.information(
                self, "Нет класса", "Сначала выберите класс, внутри которого создать представителя.")
            return
        node = self.controller.project.find_class(parent)
        name, ok = QtWidgets.QInputDialog.getText(
            self, "Новый представитель",
            "Название представителя внутри «{}»:".format(node.name if node else parent))
        if not ok or not name.strip():
            return
        try:
            self.controller.add_representative(name.strip(), parent)
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка", str(exc))
            return
        self.changed_callback()

    def rename_selected(self):
        selected = self._selected()
        if selected is None:
            return
        kind, identifier = selected
        project = self.controller.project
        if kind == "class":
            node = project.find_class(identifier)
            current = node.name if node else ""
        else:
            node = project.find_representative(identifier)
            current = node.name if node else ""
        name, ok = QtWidgets.QInputDialog.getText(self, "Переименовать", "Название:", text=current)
        if not ok or not name.strip() or name.strip() == current:
            return
        try:
            if kind == "class":
                self.controller.update_class(identifier, name=name.strip())
            else:
                self.controller.update_representative(identifier, name=name.strip())
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка", str(exc))
            return
        self.changed_callback()

    def assign_class(self):
        selected = self._selected()
        if selected is None or selected[0] != "rep":
            QtWidgets.QMessageBox.information(self, "Нет представителя",
                                              "Выберите представителя в дереве.")
            return
        items = [("Без класса", "")] + [(path, cid) for cid, path in self.controller.class_items()]
        labels = [name for name, _ in items]
        label, ok = QtWidgets.QInputDialog.getItem(self, "Класс представителя",
                                                 "Класс:", labels, 0, False)
        if not ok:
            return
        class_id = items[labels.index(label)][1]
        try:
            self.controller.update_representative(selected[1], class_id=class_id)
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка", str(exc))
            return
        self.changed_callback()

    def delete_selected(self):
        selected = self._selected()
        if selected is None:
            return
        kind, identifier = selected
        project = self.controller.project
        if kind == "class":
            node = project.find_class(identifier)
            if node is None:
                return
            subtree = project.descendants(identifier)
            reps = [r for r in project.representatives if r.class_id in subtree]
            markings = sum(len(project.markings_of_representative(r.id)) for r in reps)
            text = ("Удалить класс «{}» и всё внутри него?\n\n"
                    "Классов: {}\nПредставителей: {}\nОтметок разметки: {}").format(
                        node.name, len(subtree), len(reps), markings)
        else:
            node = project.find_representative(identifier)
            if node is None:
                return
            markings = len(project.markings_of_representative(identifier))
            text = "Удалить представителя «{}»?\n\nОтметок разметки: {}".format(node.name, markings)

        answer = QtWidgets.QMessageBox.question(
            self, "Удаление", text + "\n\nДействие можно отменить.",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No)
        if answer != QtWidgets.QMessageBox.Yes:
            return
        try:
            if kind == "class":
                self.controller.delete_class(identifier)
            else:
                self.controller.delete_representatives([identifier])
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка", str(exc))
            return
        self.changed_callback()

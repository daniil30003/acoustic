# -*- coding: utf-8 -*-
"""Классы (метки) и плоские группы проекта. Минимум полей: только имя."""

from ..qt import QtWidgets, QtGui, Qt
from .ask import yes_no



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
        self.btn_add_class = QtWidgets.QPushButton("Добавить группу")
        self.btn_add_rep = QtWidgets.QPushButton("Добавить класс")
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
        menu.addAction("Добавить группу", self.add_class)
        menu.addAction("Добавить класс", self.add_representative)
        menu.addSeparator()
        menu.addAction("Переименовать", self.rename_selected)
        menu.addAction("Назначить группу…", self.assign_class)
        menu.addAction("Удалить", self.delete_selected)
        menu.exec_(self.tree.viewport().mapToGlobal(point))

    # ---------- данные ----------

    def _selected(self):
        item = self.tree.currentItem()
        if item is None:
            return None
        return item.data(0, Qt.UserRole)

    def _class_context(self):
        """Группа, внутри которой создаём новый класс."""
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
            self._update_buttons()
            return

        project = self.controller.project

        # Группы плоские: вложенности нет.
        for node in project.classes:
            item = QtWidgets.QTreeWidgetItem(self.tree)
            item.setText(0, node.name)
            item.setData(0, Qt.UserRole, ("class", node.id))
            color = QtGui.QColor(_color_for(node.id))
            item.setForeground(0, QtGui.QBrush(color))
            font = item.font(0)
            font.setBold(True)
            item.setFont(0, font)
            reps = [r for r in project.representatives if r.class_id == node.id]
            for rep in sorted(reps, key=lambda r: r.name.lower()):
                rep_item = QtWidgets.QTreeWidgetItem(item)
                rep_item.setText(0, rep.name)
                rep_item.setData(0, Qt.UserRole, ("rep", rep.id))
                rep_item.setForeground(0, QtGui.QBrush(color.lighter(115)))

        orphans = [r for r in project.representatives if not r.class_id]
        if orphans:
            group = QtWidgets.QTreeWidgetItem(self.tree)
            group.setText(0, "Без группы (не участвуют в выборке)")
            group.setData(0, Qt.UserRole, ("unassigned", ""))
            group.setForeground(0, QtGui.QBrush(QtGui.QColor("#6b7280")))
            for rep in sorted(orphans, key=lambda r: r.name.lower()):
                item = QtWidgets.QTreeWidgetItem(group)
                item.setText(0, rep.name)
                item.setData(0, Qt.UserRole, ("rep", rep.id))

        self.tree.expandAll()
        self._update_buttons()

    def _update_buttons(self):
        opened = self.controller.is_open
        selected = self._selected()
        editable = selected is not None and selected[0] in ("class", "rep")
        self.btn_add_class.setEnabled(opened)
        self.btn_add_rep.setEnabled(opened)
        self.btn_rename.setEnabled(opened and editable)
        self.btn_delete.setEnabled(opened and editable)

    # ---------- действия ----------

    def _slug(self, name, existing):
        from ..model.naming import slugify
        return slugify(name, existing, fallback="node")

    def add_class(self):
        if not self.controller.is_open:
            return
        project = self.controller.project
        name, ok = QtWidgets.QInputDialog.getText(self, "Новая группа", "Название группы:")
        if not ok or not name.strip():
            return
        existing = {c.id for c in project.classes}
        class_id = self._slug(name.strip(), existing)
        try:
            self.controller.add_class(class_id, name.strip())
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка", str(exc))
            return
        self.changed_callback()

    def add_representative(self):
        if not self.controller.is_open:
            return
        parent = self._class_context()
        node = self.controller.project.find_class(parent) if parent else None
        label = ("Название класса (метки) в группе «{}»:".format(node.name)
                 if node is not None else "Название класса (метки), без группы:")
        name, ok = QtWidgets.QInputDialog.getText(self, "Новый класс", label)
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
        if kind not in ("class", "rep"):
            return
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
            QtWidgets.QMessageBox.information(self, "Нет класса",
                                              "Выберите класс в дереве.")
            return
        items = [("Без группы", "")] + [(path, cid) for cid, path in self.controller.class_items()]
        labels = [name for name, _ in items]
        label, ok = QtWidgets.QInputDialog.getItem(self, "Группа класса",
                                                 "Группа:", labels, 0, False)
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
        if kind not in ("class", "rep"):
            return
        project = self.controller.project
        if kind == "class":
            node = project.find_class(identifier)
            if node is None:
                return
            reps = [r for r in project.representatives if r.class_id == identifier]
            markings = sum(len(project.markings_of_representative(r.id)) for r in reps)
            text = ("Удалить группу «{}»?\n\n"
                    "Классы останутся без группы (не будут участвовать в выборке): {}\n"
                    "Отметки разметки сохранятся: {}\n"
                    "План выборки будет сброшен.").format(node.name, len(reps), markings)
        else:
            node = project.find_representative(identifier)
            if node is None:
                return
            markings = len(project.markings_of_representative(identifier))
            text = ("Удалить класс «{}»?\n\nОтметок разметки: {}\n"
                    "План выборки будет сброшен.").format(node.name, markings)

        if not yes_no(self, "Удаление", text + "\n\nДействие можно отменить."):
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

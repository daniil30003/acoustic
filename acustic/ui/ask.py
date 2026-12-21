# -*- coding: utf-8 -*-
"""Вопрос с русскими кнопками: не зависит от наличия переводов Qt."""

from ..qt import QtWidgets


def yes_no(parent, title, text, default_yes=False):
    box = QtWidgets.QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(text)
    box.setIcon(QtWidgets.QMessageBox.Question)
    yes = box.addButton("Да", QtWidgets.QMessageBox.YesRole)
    no = box.addButton("Нет", QtWidgets.QMessageBox.NoRole)
    box.setDefaultButton(yes if default_yes else no)
    box.exec() if hasattr(box, "exec") else box.exec_()
    return box.clickedButton() is yes

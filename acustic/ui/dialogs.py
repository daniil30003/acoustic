# -*- coding: utf-8 -*-
"""Диалог отчёта о проверке CSV."""

from ..qt import QtWidgets, QtGui, Qt, exec_dialog


class ReportDialog(QtWidgets.QDialog):
    def __init__(self, title, report, parent=None, allow_apply=False):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(720, 520)
        self.report = report
        self.accepted_apply = False

        layout = QtWidgets.QVBoxLayout(self)

        state = "Проверка пройдена" if report.ok else "Найдены ошибки"
        header = QtWidgets.QLabel(state + " — строк: " + str(len(report.rows)))
        font = header.font()
        font.setBold(True)
        header.setFont(font)
        layout.addWidget(header)

        view = QtWidgets.QPlainTextEdit()
        view.setReadOnly(True)
        view.setPlainText(report.text())
        view.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        layout.addWidget(view, 1)

        buttons = QtWidgets.QDialogButtonBox()
        if allow_apply and report.ok and report.rows:
            apply_btn = buttons.addButton("Применить импорт", QtWidgets.QDialogButtonBox.AcceptRole)
            apply_btn.clicked.connect(self._apply)
        buttons.addButton(QtWidgets.QDialogButtonBox.Close).clicked.connect(self.reject)
        layout.addWidget(buttons)

    def _apply(self):
        self.accepted_apply = True
        self.accept()

    @staticmethod
    def show_report(title, report, parent=None, allow_apply=False):
        dlg = ReportDialog(title, report, parent, allow_apply)
        exec_dialog(dlg)
        return dlg.accepted_apply

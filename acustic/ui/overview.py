# -*- coding: utf-8 -*-
"""Обзорная полоса: весь файл, рамка текущего вида, курсор и фрагменты."""

from ..qt import QtWidgets, QtCore, QtGui, Qt, Signal
from . import theme
from .theme import C

HEIGHT = 26


def clamp_view(start, span, duration):
    duration = max(0.0, float(duration))
    span = max(0.001, min(float(span), max(0.001, duration)))
    limit = max(0.0, duration - span)
    return max(0.0, min(float(start), limit)), span


class Overview(QtWidgets.QWidget):
    viewMoved = Signal(float)
    seekRequested = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._duration = 0.0
        self._view = (0.0, 1.0)
        self._playhead = 0.0
        self._marks = []
        self._grab = None
        self.setFixedHeight(HEIGHT)
        self.setMinimumWidth(120)
        self.setCursor(Qt.PointingHandCursor)
        theme.NOTIFIER.changed.connect(lambda *_: self.update())

    def set_duration(self, duration):
        self._duration = max(0.0, float(duration or 0.0))
        self.update()

    def set_view(self, start, end):
        self._view = (float(start), float(end))
        self.update()

    def set_playhead(self, value):
        self._playhead = float(value)
        self.update()

    def set_marks(self, marks):
        self._marks = list(marks)
        self.update()

    def _x(self, t):
        if self._duration <= 0:
            return 0
        return int(float(t) / self._duration * max(1, self.width()))

    def _time(self, x):
        if self._duration <= 0:
            return 0.0
        return max(0.0, min(self._duration, x / float(max(1, self.width())) * self._duration))

    def _span(self):
        a, b = self._view
        return max(0.001, b - a)

    def mousePressEvent(self, event):
        if self._duration <= 0:
            return
        x = event.position().x() if hasattr(event, "position") else event.pos().x()
        time = self._time(x)
        if event.button() == Qt.RightButton:
            self.seekRequested.emit(time)
            return
        if event.button() != Qt.LeftButton:
            return
        a, _b = self._view
        span = self._span()
        if a <= time <= a + span:
            self._grab = time - a
        else:
            self._grab = span / 2.0
            start, _ = clamp_view(time - self._grab, span, self._duration)
            self.viewMoved.emit(start)

    def mouseMoveEvent(self, event):
        if self._grab is None or self._duration <= 0:
            return
        x = event.position().x() if hasattr(event, "position") else event.pos().x()
        start, _ = clamp_view(self._time(x) - self._grab, self._span(), self._duration)
        self.viewMoved.emit(start)

    def mouseReleaseEvent(self, event):
        self._grab = None

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        rect = self.rect().adjusted(0, 0, -1, -1)
        painter.fillRect(self.rect(), QtGui.QColor(C["surface_alt"]))
        painter.setPen(QtGui.QPen(QtGui.QColor(C["border"]), 1))
        painter.drawRect(rect)
        for onset, offset, color in self._marks:
            x0, x1 = self._x(onset), self._x(offset)
            fill = QtGui.QColor(color)
            fill.setAlpha(150)
            painter.fillRect(QtCore.QRect(x0, 4, max(2, x1 - x0), self.height() - 8), fill)
        if self._duration > 0:
            a, b = self._view
            x0, x1 = self._x(a), self._x(b)
            view = QtCore.QRect(x0, 1, max(6, x1 - x0), self.height() - 2)
            tint = QtGui.QColor(C["accent"])
            tint.setAlpha(46)
            painter.fillRect(view, tint)
            painter.setPen(QtGui.QPen(QtGui.QColor(C["accent"]), 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(view)
            painter.setPen(QtGui.QPen(QtGui.QColor(C["playhead"]), 2))
            px = self._x(self._playhead)
            painter.drawLine(px, 1, px, self.height() - 1)
        painter.end()

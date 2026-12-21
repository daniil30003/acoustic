# -*- coding: utf-8 -*-
"""Векторные иконки, нарисованные кодом: без файлов-картинок и без глифов.

Цвет берётся из активной темы, поэтому иконки перекрашиваются вместе с ней.
Кэш ключуется именем, ролью цвета, размером и темой.
"""

import math

from ..qt import QtCore, QtGui, Qt
from . import theme

_CACHE = {}


def _draw_arrow_head(painter, x, y, angle, size, color):
    painter.setPen(Qt.NoPen)
    painter.setBrush(color)
    points = []
    for offset, radius in ((0.0, size), (2.5, size * 0.82), (-2.5, size * 0.82)):
        a = angle + offset
        points.append(QtCore.QPointF(x + radius * math.cos(a), y + radius * math.sin(a)))
    painter.drawPolygon(QtGui.QPolygonF(points))


def _stroke(painter, color, width):
    pen = QtGui.QPen(color, width)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)


def icon(name, role="text", size=18):
    key = (name, role, size, theme.name())
    if key in _CACHE:
        return _CACHE[key]
    color = QtGui.QColor(theme.C.get(role, theme.C["text"]))
    pixmap = QtGui.QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
    s = size / 18.0

    def P(x, y):
        return QtCore.QPointF(x * s, y * s)

    def R(x, y, w, h):
        return QtCore.QRectF(x * s, y * s, w * s, h * s)

    painter.setPen(Qt.NoPen)
    painter.setBrush(color)

    if name == "play":
        painter.drawPolygon(QtGui.QPolygonF([P(5.4, 3.2), P(15.0, 9.0), P(5.4, 14.8)]))
    elif name == "pause":
        painter.drawRoundedRect(R(4.8, 3.4, 3.2, 11.2), 1.1 * s, 1.1 * s)
        painter.drawRoundedRect(R(10.0, 3.4, 3.2, 11.2), 1.1 * s, 1.1 * s)
    elif name == "stop":
        painter.drawRoundedRect(R(4.4, 4.4, 9.2, 9.2), 1.6 * s, 1.6 * s)
    elif name in ("undo", "redo"):
        mirror = name == "redo"
        _stroke(painter, color, 1.9 * s)
        path = QtGui.QPainterPath()
        path.moveTo(P(13.4, 13.6))
        path.lineTo(P(13.4, 10.2))
        path.quadTo(P(13.4, 8.4), P(11.2, 8.4))
        path.lineTo(P(6.2, 8.4))
        if mirror:
            transform = QtGui.QTransform()
            transform.translate(18 * s, 0)
            transform.scale(-1, 1)
            path = transform.map(path)
        painter.drawPath(path)
        _draw_arrow_head(painter, 6.0 * s if not mirror else 12.0 * s, 8.4 * s,
                         math.pi if not mirror else 0.0, 3.5 * s, color)
    elif name == "fit":
        _stroke(painter, color, 1.7 * s)
        for cx, cy, dx, dy in ((3.0, 3.0, 1, 1), (15.0, 3.0, -1, 1),
                               (3.0, 15.0, 1, -1), (15.0, 15.0, -1, -1)):
            painter.drawLine(P(cx, cy), P(cx + 3.6 * dx, cy))
            painter.drawLine(P(cx, cy), P(cx, cy + 3.6 * dy))
        painter.drawLine(P(6.4, 9.0), P(11.6, 9.0))
        _draw_arrow_head(painter, 6.2 * s, 9.0 * s, math.pi, 2.4 * s, color)
        _draw_arrow_head(painter, 11.8 * s, 9.0 * s, 0.0, 2.4 * s, color)
    elif name == "loop":
        _stroke(painter, color, 1.8 * s)
        rect = R(3.6, 3.6, 10.8, 10.8)
        path = QtGui.QPainterPath()
        path.arcMoveTo(rect, 70)
        path.arcTo(rect, 70, 285)
        painter.drawPath(path)
        a = math.radians(70)
        _draw_arrow_head(painter, (9.0 + 5.4 * math.cos(a)) * s,
                         (9.0 - 5.4 * math.sin(a)) * s, math.radians(200), 3.1 * s, color)
    elif name == "magnet":
        _stroke(painter, color, 2.6 * s)
        path = QtGui.QPainterPath()
        path.moveTo(P(4.6, 4.0))
        path.lineTo(P(4.6, 9.4))
        path.arcTo(R(4.6, 4.4, 8.8, 10.0), 180, -180)
        path.lineTo(P(13.4, 4.0))
        painter.drawPath(path)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QtGui.QColor(theme.C["accent"]))
        painter.drawRect(R(3.3, 3.0, 2.6, 2.2))
        painter.drawRect(R(12.1, 3.0, 2.6, 2.2))
    elif name in ("sound", "mute"):
        painter.drawPolygon(QtGui.QPolygonF([
            P(2.6, 6.8), P(5.4, 6.8), P(8.8, 3.6), P(8.8, 14.4),
            P(5.4, 11.2), P(2.6, 11.2)]))
        if name == "sound":
            _stroke(painter, color, 1.5 * s)
            for radius in (3.0, 5.4):
                path = QtGui.QPainterPath()
                path.arcMoveTo(R(9.0 - radius, 9.0 - radius, radius * 2, radius * 2), -52)
                path.arcTo(R(9.0 - radius, 9.0 - radius, radius * 2, radius * 2), -52, 104)
                painter.drawPath(path)
        else:
            _stroke(painter, QtGui.QColor(theme.C["danger"]), 1.9 * s)
            painter.drawLine(P(11.4, 6.4), P(16.0, 11.6))
            painter.drawLine(P(16.0, 6.4), P(11.4, 11.6))
    elif name == "sidebar":
        _stroke(painter, color, 1.7 * s)
        painter.drawRoundedRect(R(2.6, 3.4, 12.8, 11.2), 2.0 * s, 2.0 * s)
        painter.drawLine(P(7.0, 3.4), P(7.0, 14.6))
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawRect(R(3.6, 4.6, 2.4, 8.8))
    elif name == "plus":
        painter.drawRoundedRect(R(8.0, 3.4, 2.0, 11.2), 0.9 * s, 0.9 * s)
        painter.drawRoundedRect(R(3.4, 8.0, 11.2, 2.0), 0.9 * s, 0.9 * s)
    elif name == "folder":
        painter.drawPolygon(QtGui.QPolygonF([
            P(2.4, 4.6), P(7.0, 4.6), P(8.6, 6.6), P(15.6, 6.6),
            P(15.6, 13.8), P(2.4, 13.8)]))
    elif name == "trash":
        painter.drawRoundedRect(R(3.2, 4.4, 11.6, 1.8), 0.8 * s, 0.8 * s)
        painter.drawRoundedRect(R(7.0, 2.6, 4.0, 1.6), 0.7 * s, 0.7 * s)
        path = QtGui.QPainterPath()
        path.moveTo(P(4.6, 6.6))
        path.lineTo(P(5.5, 15.0))
        path.lineTo(P(12.5, 15.0))
        path.lineTo(P(13.4, 6.6))
        path.closeSubpath()
        painter.drawPath(path)
        _stroke(painter, QtGui.QColor(theme.C["surface"]), 1.2 * s)
        painter.drawLine(P(7.6, 8.4), P(7.9, 13.2))
        painter.drawLine(P(10.4, 8.4), P(10.1, 13.2))
    elif name == "search":
        _stroke(painter, color, 1.9 * s)
        painter.drawEllipse(R(3.4, 3.4, 8.4, 8.4))
        painter.drawLine(P(10.6, 10.6), P(15.0, 15.0))
    elif name in ("chevron_down", "chevron_right"):
        _stroke(painter, color, 2.0 * s)
        path = QtGui.QPainterPath()
        if name == "chevron_down":
            path.moveTo(P(4.4, 6.8))
            path.lineTo(P(9.0, 11.6))
            path.lineTo(P(13.6, 6.8))
        else:
            path.moveTo(P(6.8, 4.4))
            path.lineTo(P(11.6, 9.0))
            path.lineTo(P(6.8, 13.6))
        painter.drawPath(path)
    else:
        painter.drawEllipse(R(4.0, 4.0, 10.0, 10.0))

    painter.end()
    result = QtGui.QIcon(pixmap)
    _CACHE[key] = result
    return result


def clear_cache():
    _CACHE.clear()

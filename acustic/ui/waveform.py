# -*- coding: utf-8 -*-
"""Волна: линейка с шапкой бегунка, фокус-клип, память выделения для двойного клика."""

import math

import numpy as np

from ..qt import QtWidgets, QtCore, QtGui, Qt, Signal, event_pos
from ..audio.peaks import compute_peaks
from . import theme
from .theme import C
from .hittest import resolve_double, pick_mark, press_action, merge_span

try:
    import pyqtgraph as pg
    HAVE_PYQTGRAPH = True
except Exception:
    pg = None
    HAVE_PYQTGRAPH = False

RULER_H = 20
HEAD_W = 13
HEAD_H = 15
HEADER_H = 18
HANDLE_W = 9
HANDLE_H = 16
GRAB = 8
STEPS = [0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0, 60.0, 300.0]


def class_color(class_id):
    return theme.class_color(class_id)


def _set_brush(item, brush):
    """LinearRegionItem.setBrush есть не во всех версиях pyqtgraph."""
    if hasattr(item, "setBrush"):
        item.setBrush(brush)
    else:
        item.brush = brush
        item.update()


def _set_pen(item, pen):
    """У старых LinearRegionItem нет setPen — красим внутренние линии."""
    if hasattr(item, "setPen"):
        item.setPen(pen)
        return
    item.pen = pen
    for line in getattr(item, "lines", []):
        if hasattr(line, "setPen"):
            line.setPen(pen)
        else:
            line.pen = pen
            line.update()
    item.update()


if HAVE_PYQTGRAPH:
    class _Plot(pg.PlotWidget):
        def __init__(self, owner):
            super().__init__()
            self._owner = owner

        def _time(self, event):
            point = self.plotItem.vb.mapSceneToView(self.mapToScene(event_pos(event)))
            return float(point.x())

        def drawForeground(self, painter, rect):
            super().drawForeground(painter, rect)
            painter.save()
            painter.resetTransform()
            self._owner._paint_overlay(painter)
            painter.restore()

        def wheelEvent(self, event):
            delta = event.angleDelta().y() if hasattr(event, "angleDelta") else 0
            shift = bool(event.modifiers() & Qt.ShiftModifier)
            self._owner._on_wheel(delta, self._time(event), shift)
            event.accept()

        def mousePressEvent(self, event):
            pos = event_pos(event)
            if event.button() == Qt.MiddleButton:
                self._owner._middle(self._time(event), pos.x(), event.modifiers())
                event.accept()
                return
            if event.button() == Qt.RightButton:
                self._owner._context(self._time(event))
                event.accept()
                return
            if event.button() == Qt.LeftButton:
                self._owner._press(self._time(event), pos.x(), pos.y(),
                                 event.modifiers())
                event.accept()
                return
            super().mousePressEvent(event)

        def mouseMoveEvent(self, event):
            pos = event_pos(event)
            if self._owner._panning:
                self._owner._pan_move(pos.x())
                event.accept()
                return
            if self._owner._mode:
                self._owner._move(self._time(event))
                event.accept()
                return
            self._owner._hover(pos.x(), pos.y())
            super().mouseMoveEvent(event)

        def mouseReleaseEvent(self, event):
            if event.button() == Qt.MiddleButton and self._owner._panning:
                self._owner._pan_end()
                event.accept()
                return
            if self._owner._mode:
                self._owner._release(self._time(event))
                event.accept()
                return
            super().mouseReleaseEvent(event)

        def mouseDoubleClickEvent(self, event):
            if event.button() == Qt.LeftButton:
                pos = event_pos(event)
                self._owner._double(self._time(event), pos.x(), pos.y())
                event.accept()
                return
            super().mouseDoubleClickEvent(event)


class WaveformView(QtWidgets.QWidget):
    selectionChanged = Signal(float, float)
    seekRequested = Signal(float)
    viewChanged = Signal(float, float)
    createRequested = Signal(float, float)
    assignRequested = Signal(float, float)
    markingActivated = Signal(str)
    markingSelected = Signal(str)
    markingEdited = Signal(str, float, float)
    focusCleared = Signal()
    contextRequested = Signal(float, str)
    scrubStarted = Signal()
    scrubMoved = Signal(float)
    scrubFinished = Signal(float)
    markingCopied = Signal(str, float, float)
    playRequested = Signal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._data = None
        self._sample_rate = 0
        self._duration = 0.0
        self._selection = (0.0, 0.0)
        self._press_selection = (0.0, 0.0)
        self._snap = None
        self._marks = []
        self._overlays = []
        self._focus = None
        self._mode = None
        self._grab = 0.0
        self._origin = (0.0, 0.0)
        self._preview = None
        self._drag_start = 0.0
        self._create_preview = None
        self._drag_mark = None
        self._drag_lane = ""
        self._hover_mark = None
        self._panning = False
        self._pan_x = 0
        self._pan_view = (0.0, 0.0)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        if not HAVE_PYQTGRAPH:
            self._plot = None
            label = QtWidgets.QLabel("Для отображения волны установите pyqtgraph")
            label.setAlignment(Qt.AlignCenter)
            layout.addWidget(label)
            return

        self._plot = _Plot(self)
        self._plot.setMenuEnabled(False)
        self._plot.setMouseEnabled(x=False, y=False)
        self._plot.setMouseTracking(True)
        self._plot.setMinimumHeight(180)
        vb = self._plot.getPlotItem().getViewBox()
        vb.enableAutoRange(axis="y", enable=False)
        vb.setRange(yRange=(-1.05, 1.05), padding=0)
        layout.addWidget(self._plot, 1)

        self._curve_min = pg.PlotDataItem([], [])
        self._curve_max = pg.PlotDataItem([], [])
        self._fill = pg.FillBetweenItem(self._curve_min, self._curve_max)
        self._plot.addItem(self._curve_min)
        self._plot.addItem(self._curve_max)
        self._plot.addItem(self._fill)

        self._band = pg.LinearRegionItem(values=(0, 0), movable=False)
        self._band.setZValue(9)
        self._plot.addItem(self._band, ignoreBounds=True)

        self._playhead = pg.InfiniteLine(pos=0.0, angle=90, movable=False)
        self._playhead.setZValue(12)
        self._plot.addItem(self._playhead, ignoreBounds=True)

        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._redraw)
        vb.sigRangeChanged.connect(self._on_range)

        self.apply_theme()
        theme.NOTIFIER.changed.connect(lambda *_: self.apply_theme())

    # ---------- тема ----------

    def apply_theme(self):
        if self._plot is None:
            return
        self._plot.setBackground(C["plot_bg"])
        self._plot.showGrid(x=True, y=False, alpha=0.22 if C["is_dark"] else 0.16)
        for name in ("bottom", "left"):
            axis = self._plot.getAxis(name)
            axis.setPen(pg.mkPen(C["border_strong"]))
            axis.setTextPen(pg.mkPen(C["plot_fg"]))
        pen = pg.mkPen(C["wave"], width=1)
        self._curve_min.setPen(pen)
        self._curve_max.setPen(pen)
        fill = QtGui.QColor(C["wave"])
        fill.setAlpha(int(C["wave_fill_alpha"]))
        self._fill.setBrush(pg.mkBrush(fill))
        band = QtGui.QColor(C["accent"])
        band.setAlpha(int(C["sel_alpha"]))
        edge = QtGui.QColor(C["accent"])
        edge.setAlpha(130)
        _set_brush(self._band, pg.mkBrush(band))
        _set_pen(self._band, pg.mkPen(edge, width=1))
        self._playhead.setPen(pg.mkPen(C["playhead"], width=2))
        self.set_markings(self._marks)
        self._redraw()
        self._plot.viewport().update()

    # ---------- данные ----------

    def set_audio(self, data, sample_rate, duration):
        self._data = data
        self._sample_rate = int(sample_rate or 0)
        self._duration = float(duration or 0.0)
        self._selection = (0.0, 0.0)
        self._press_selection = (0.0, 0.0)
        if self._plot is None:
            return
        self._plot.getPlotItem().getViewBox().setLimits(
            xMin=0.0, xMax=max(self._duration, 0.1), minXRange=0.005)
        self.set_markings(self._marks)
        self.fit()

    def clear_audio(self):
        self._data = None
        self._duration = 0.0
        self._focus = None
        if self._plot is None:
            return
        self._curve_min.setData([], [])
        self._curve_max.setData([], [])
        self._band.setRegion((0, 0))
        self.set_markings([])

    def duration(self):
        return self._duration

    def set_markings(self, marks):
        self._marks = list(marks)
        if self._focus and not any(m["id"] == self._focus for m in self._marks):
            self._focus = None
        if self._plot is None:
            return
        for item in self._overlays:
            self._plot.removeItem(item)
        self._overlays = []
        ordered = sorted(self._marks, key=lambda m: -(m["offset"] - m["onset"]))
        for rank, mark in enumerate(ordered):
            if mark["id"] == self._focus:
                continue
            active = bool(mark.get("active"))
            color = QtGui.QColor(mark.get("color") or C["muted"])
            brush = QtGui.QColor(color)
            brush.setAlpha(int(C["mark_active"] if active else C["mark_idle"]))
            edge = QtGui.QColor(color)
            edge.setAlpha(165 if active else 80)
            span = (0.06, 0.94) if active else (0.3, 0.7)
            try:
                item = pg.LinearRegionItem(values=(mark["onset"], mark["offset"]),
                                           movable=False, span=span,
                                           brush=pg.mkBrush(brush),
                                           pen=pg.mkPen(edge, width=1))
            except TypeError:
                item = pg.LinearRegionItem(values=(mark["onset"], mark["offset"]),
                                           movable=False,
                                           brush=pg.mkBrush(brush),
                                           pen=pg.mkPen(edge, width=1))
            item.setZValue((6 if active else 4) + rank * 0.02)
            self._plot.addItem(item, ignoreBounds=True)
            self._overlays.append(item)
        self._plot.viewport().update()

    def set_focus(self, mark_id):
        self._focus = mark_id or None
        self._preview = None
        self.set_markings(self._marks)

    def focused(self):
        return self._focus

    def _focused_mark(self):
        if not self._focus:
            return None
        for mark in self._marks:
            if mark["id"] == self._focus:
                return mark
        return None

    def mark_at(self, time):
        return pick_mark(self._marks, time)

    # ---------- координаты ----------

    def _px(self, t):
        if self._plot is None:
            return 0
        vb = self._plot.getPlotItem().getViewBox()
        scene = vb.mapViewToScene(QtCore.QPointF(float(t), 0.0))
        return self._plot.mapFromScene(scene).x()

    def _py(self, value):
        if self._plot is None:
            return 0
        vb = self._plot.getPlotItem().getViewBox()
        scene = vb.mapViewToScene(QtCore.QPointF(0.0, float(value)))
        return self._plot.mapFromScene(scene).y()

    def _clip_rect(self):
        mark = self._focused_mark()
        if mark is None or self._plot is None:
            return None
        onset, offset = self._preview if self._preview else (mark["onset"], mark["offset"])
        x0, x1 = self._px(onset), self._px(offset)
        top = self._py(1.05) + RULER_H + 2
        bottom = self._py(-1.05)
        return QtCore.QRect(min(x0, x1), top, max(2, abs(x1 - x0)),
                            max(24, bottom - top)), onset, offset

    # ---------- вид ----------

    def fit(self):
        self.set_view(0.0, max(self._duration, 0.1))

    def zoom(self, factor, center=None):
        start, end = self.current_view()
        if center is None:
            center = (start + end) / 2.0
        span = max(0.01, (end - start) * float(factor))
        ratio = (center - start) / max(1e-9, end - start)
        self.set_view(center - span * ratio, center + span * (1 - ratio))

    def set_view(self, start, end):
        if self._plot is None:
            return
        start = max(0.0, float(start))
        end = min(max(self._duration, 0.1), float(end))
        if end - start < 0.005:
            end = start + 0.005
        self._plot.getPlotItem().getViewBox().setRange(xRange=(start, end), padding=0)
        self._plot.viewport().update()

    def current_view(self):
        if self._plot is None:
            return (0.0, self._duration)
        (x0, x1), _ = self._plot.getPlotItem().getViewBox().viewRange()
        return (float(x0), float(x1))

    def shift_view(self, delta_seconds):
        start, end = self.current_view()
        span = end - start
        limit = max(0.0, max(self._duration, 0.1) - span)
        new_start = min(limit, max(0.0, start + float(delta_seconds)))
        self.set_view(new_start, new_start + span)

    def playhead(self):
        if self._plot is None:
            return 0.0
        return float(self._playhead.value())

    def set_playhead(self, seconds):
        if self._plot is None:
            return
        self._playhead.setPos(max(0.0, min(self._duration, float(seconds))))
        self._plot.viewport().update()

    def set_snap(self, step):
        self._snap = float(step) if step and float(step) > 0 else None

    def _snapped(self, value):
        if self._snap:
            return round(value / self._snap) * self._snap
        return value

    def _clamp(self, value):
        return max(0.0, min(self._duration, value))

    # ---------- перемотка ----------

    def _pan_start(self, x):
        self._panning = True
        self._pan_x = float(x)
        self._pan_view = self.current_view()
        if self._plot is not None:
            self._plot.setCursor(Qt.ClosedHandCursor)

    def _pan_move(self, x):
        start, end = self._pan_view
        span = end - start
        width = max(1, self._plot.width() if self._plot is not None else 1)
        delta = (float(x) - self._pan_x) / float(width) * span
        limit = max(0.0, max(self._duration, 0.1) - span)
        new_start = min(limit, max(0.0, start - delta))
        self.set_view(new_start, new_start + span)

    def _pan_end(self):
        self._panning = False
        if self._plot is not None:
            self._plot.unsetCursor()

    # ---------- выделение ----------

    def selection(self):
        return self._selection

    def set_selection(self, start, end):
        start = self._clamp(float(start))
        end = self._clamp(float(end))
        if end < start:
            start, end = end, start
        self._selection = (start, end)
        if self._plot is not None:
            self._band.setRegion((start, end))
        self.selectionChanged.emit(start, end)

    def select_all(self):
        self.set_selection(0.0, self._duration)

    def clear_selection(self):
        self.set_selection(0.0, 0.0)

    # ---------- фокус-модель ----------

    def _head_hit(self, x, y):
        if self._plot is None:
            return False
        if y > RULER_H + 3:
            return False
        return abs(x - self._px(self.playhead())) <= HEAD_W // 2 + 4 or y <= RULER_H

    def _hit(self, x, y):
        clip = self._clip_rect()
        if clip is None:
            return None
        rect, _, _ = clip
        if abs(x - rect.left()) <= GRAB and rect.top() - 4 <= y <= rect.bottom():
            return "left"
        if abs(x - rect.right()) <= GRAB and rect.top() - 4 <= y <= rect.bottom():
            return "right"
        if rect.left() < x < rect.right() and rect.top() <= y <= rect.bottom():
            return "move"
        return None

    def _hover(self, x, y):
        if self._plot is None:
            return
        hover = None
        if self._head_hit(x, y):
            cursor = Qt.SizeHorCursor
        else:
            candidates = self._marks_at(x)
            if candidates:
                best = candidates[0]
                hover = best["id"]
                x0, x1 = self._px(best["onset"]), self._px(best["offset"])
                cursor = (Qt.SizeHorCursor if abs(x - x0) <= GRAB or abs(x - x1) <= GRAB
                          else Qt.OpenHandCursor)
            else:
                cursor = Qt.CrossCursor
        if hover != self._hover_mark:
            self._hover_mark = hover
            self._plot.viewport().update()
        self._plot.setCursor(cursor)

    def _marks_at(self, x):
        """Фрагменты под курсором, верхний (самый узкий) первым."""
        found = []
        for index, mark in enumerate(self._marks):
            x0 = self._px(mark["onset"])
            x1 = self._px(mark["offset"])
            if x0 - GRAB <= x <= x1 + GRAB:
                found.append((mark["offset"] - mark["onset"], -index, mark))
        found.sort(key=lambda item: (item[0], item[1]))
        return [item[2] for item in found]

    def _middle(self, time, x, modifiers=None):
        """СКМ — панорама вида."""
        self._pan_start(x)

    def _press(self, time, x, y, modifiers=None):
        """Пусто -> создать, занято -> править; Shift — выделение, линейка — курсор."""
        time = self._snapped(self._clamp(time))
        self._press_selection = self._selection
        self._preview = None
        self._create_preview = None
        shift = bool(modifiers & Qt.ShiftModifier) if modifiers is not None else False
        copy = bool(modifiers & Qt.ControlModifier) if modifiers is not None else False
        on_ruler = self._head_hit(x, y)
        best, edge = None, None
        if not on_ruler and not shift:
            candidates = self._marks_at(x)
            if candidates:
                best = candidates[0]
                x0, x1 = self._px(best["onset"]), self._px(best["offset"])
                if abs(x - x0) <= GRAB:
                    edge = "left"
                elif abs(x - x1) <= GRAB:
                    edge = "right"
                else:
                    edge = "move"
        action = press_action(best["id"] if best else "", edge, shift, on_ruler, copy)
        if action == "scrub":
            self._mode = "scrub"
            self.set_playhead(time)
            self.scrubStarted.emit()
            self.scrubMoved.emit(time)
            cursor = Qt.SizeHorCursor
        elif action == "select":
            self._mode = "select"
            self._drag_start = time
            self.set_selection(time, time)
            cursor = Qt.CrossCursor
        elif action == "create":
            self._mode = "create"
            self._drag_start = time
            self._create_preview = (time, time)
            cursor = Qt.CrossCursor
        else:
            self._mode = action
            self._drag_mark = best["id"]
            self._drag_lane = best.get("lane") or ""
            self._grab = time
            self._origin = (best["onset"], best["offset"])
            self._preview = self._origin
            cursor = Qt.SizeHorCursor if action in ("left", "right") else Qt.ClosedHandCursor
            if best["id"] != self._focus:
                self._focus = best["id"]
                self.set_markings(self._marks)
                self.markingSelected.emit(best["id"])
        if self._plot is not None:
            self._plot.setCursor(cursor)
            self._plot.viewport().update()

    def _move(self, time):
        time = self._snapped(self._clamp(time))
        if self._mode == "scrub":
            self.set_playhead(time)
            self.scrubMoved.emit(time)
            return
        if self._mode == "select":
            self.set_selection(min(self._drag_start, time), max(self._drag_start, time))
        elif self._mode == "create":
            self._create_preview = (min(self._drag_start, time), max(self._drag_start, time))
        elif self._mode in ("move", "copy"):
            onset, offset = self._origin
            length = offset - onset
            limit = max(0.0, self._duration - length)
            new_onset = max(0.0, min(limit, onset + (time - self._grab)))
            self._preview = (new_onset, new_onset + length)
        elif self._mode == "left":
            onset, offset = self._origin
            self._preview = (max(0.0, min(time, offset - 0.01)), offset)
        elif self._mode == "right":
            onset, offset = self._origin
            self._preview = (onset, min(self._duration, max(time, onset + 0.01)))
        if self._plot is not None:
            self._plot.viewport().update()

    def _release(self, time):
        mode = self._mode
        self._mode = None
        if self._plot is not None:
            self._plot.unsetCursor()
        time = self._snapped(self._clamp(time))
        if mode == "scrub":
            self.set_playhead(time)
            self.scrubFinished.emit(time)
            return
        if mode == "select":
            if abs(time - self._drag_start) < 0.005:
                self.set_selection(0.0, 0.0)
                self.set_playhead(time)
                self.seekRequested.emit(time)
            else:
                self.set_selection(min(self._drag_start, time), max(self._drag_start, time))
            return
        if mode == "create":
            a, b = sorted((self._drag_start, time))
            self._create_preview = None
            if b - a >= 0.01:
                self.createRequested.emit(a, b)
            else:
                self.set_playhead(time)
                self.seekRequested.emit(time)
        elif mode in ("move", "copy", "left", "right") and self._preview:
            onset, offset = self._preview
            mark_id = self._drag_mark
            self._preview = None
            self._drag_mark = None
            changed = (abs(onset - self._origin[0]) > 1e-6 or
                       abs(offset - self._origin[1]) > 1e-6)
            if offset - onset >= 0.01 and (changed or mode == "copy"):
                if mode == "copy":
                    self.markingCopied.emit(mark_id, round(onset, 4), round(offset, 4))
                else:
                    self.markingEdited.emit(mark_id, round(onset, 4), round(offset, 4))
        if self._plot is not None:
            self._plot.viewport().update()

    def _double(self, time, x, y):
        time = self._clamp(time)
        decision = resolve_double(self._press_selection, self._selection, time,
                                  self._focused_mark(), self._marks, self._duration)
        if decision["kind"] == "play":
            if decision["mark_id"]:
                self.markingSelected.emit(decision["mark_id"])
                self.markingActivated.emit(decision["mark_id"])
            else:
                self.playRequested.emit(decision["onset"], decision["offset"])
            return
        onset, offset = decision["onset"], decision["offset"]
        if offset - onset >= 0.01:
            self.clear_selection()
            self.assignRequested.emit(onset, offset)

    def _context(self, time):
        time = self._clamp(time)
        mark_id = self.mark_at(time)
        if mark_id:
            self.markingSelected.emit(mark_id)
        self.contextRequested.emit(time, mark_id or "")

    def _on_wheel(self, delta, center, shift=False):
        if delta == 0:
            return
        if shift:
            start, end = self.current_view()
            self.shift_view(-(end - start) * 0.18 * (1 if delta > 0 else -1))
            return
        self.zoom(0.85 if delta > 0 else 1.0 / 0.85, center)

    # ---------- отрисовка ----------

    def _ruler_step(self, span, width):
        target = span * 90.0 / max(120.0, float(width))
        for step in STEPS:
            if step >= target:
                return step
        return STEPS[-1]

    def _paint_ruler(self, painter):
        width = self._plot.width()
        painter.fillRect(QtCore.QRect(0, 0, width, RULER_H), QtGui.QColor(C["ruler_bg"]))
        painter.setPen(QtGui.QPen(QtGui.QColor(C["ruler_line"]), 1))
        painter.drawLine(0, RULER_H - 1, width, RULER_H - 1)

        start, end = self.current_view()
        step = self._ruler_step(end - start, width)
        font = painter.font()
        font.setPointSizeF(max(7.0, font.pointSizeF() - 1.0))
        font.setBold(False)
        painter.setFont(font)
        decimals = 2 if step < 0.1 else (1 if step < 1 else 0)
        tick = math.ceil(start / step) * step
        guard = 0
        while tick <= end and guard < 400:
            x = self._px(tick)
            painter.setPen(QtGui.QPen(QtGui.QColor(C["ruler_line"]), 1))
            painter.drawLine(x, RULER_H - 6, x, RULER_H - 1)
            painter.setPen(QtGui.QColor(C["ruler_text"]))
            painter.drawText(QtCore.QRect(x + 3, 0, 70, RULER_H - 3),
                             Qt.AlignVCenter | Qt.AlignLeft,
                             "{:.{d}f}".format(tick, d=decimals))
            tick += step
            guard += 1

        x = self._px(self.playhead())
        head = QtCore.QRect(x - HEAD_W // 2, 1, HEAD_W, HEAD_H)
        painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
        head_color = QtGui.QColor(C["playhead"])
        painter.setPen(QtGui.QPen(head_color.darker(140), 1))
        painter.setBrush(head_color)
        painter.drawRoundedRect(head, 3, 3)
        painter.setPen(QtGui.QPen(QtGui.QColor(theme.on_color(C["playhead"])), 1))
        cx = head.center().x()
        painter.drawLine(cx - 2, head.top() + 4, cx - 2, head.bottom() - 4)
        painter.drawLine(cx + 2, head.top() + 4, cx + 2, head.bottom() - 4)
        tail = QtGui.QPolygon([QtCore.QPoint(head.left() + 2, head.bottom()),
                               QtCore.QPoint(head.right() - 2, head.bottom()),
                               QtCore.QPoint(cx, head.bottom() + 4)])
        painter.setPen(Qt.NoPen)
        painter.setBrush(head_color)
        painter.drawPolygon(tail)

    def _bubble(self, painter, cx, y, text, width=170):
        rect = QtCore.QRect(int(cx - width / 2), int(y), int(width), 18)
        painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
        painter.setBrush(QtGui.QColor(C["overlay"]))
        painter.setPen(QtGui.QPen(QtGui.QColor(C["success"]), 1))
        painter.drawRoundedRect(rect, 4, 4)
        painter.setPen(QtGui.QColor(C["text"]))
        painter.drawText(rect, Qt.AlignCenter, text)
        painter.setRenderHint(QtGui.QPainter.Antialiasing, False)

    def _paint_grid(self, painter):
        if not self._snap:
            return
        start, end = self.current_view()
        if end <= start or self._px(start + self._snap) - self._px(start) < 8:
            return
        color = QtGui.QColor(C["grid"])
        color.setAlpha(120)
        painter.setPen(QtGui.QPen(color, 1))
        tick = math.ceil(start / self._snap) * self._snap
        guard = 0
        while tick <= end and guard < 600:
            x = self._px(tick)
            painter.drawLine(x, RULER_H + 1, x, self._plot.height())
            tick += self._snap
            guard += 1

    def _paint_hover(self, painter):
        if not self._hover_mark or self._hover_mark == self._focus:
            return
        mark = next((m for m in self._marks if m["id"] == self._hover_mark), None)
        if mark is None:
            return
        x0, x1 = self._px(mark["onset"]), self._px(mark["offset"])
        top = self._py(1.05) + RULER_H + 2
        bottom = self._py(-1.05)
        rect = QtCore.QRect(min(x0, x1), top, max(2, abs(x1 - x0)), max(8, bottom - top))
        painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QtGui.QPen(QtGui.QColor(mark.get("color") or C["accent"]), 2))
        painter.drawRoundedRect(rect, 4, 4)
        painter.setRenderHint(QtGui.QPainter.Antialiasing, False)

    def _paint_merge_ghost(self, painter):
        if not self._preview or not self._drag_lane:
            return
        a, b, ids = merge_span(self._marks, self._drag_lane,
                               self._preview[0], self._preview[1], ignore=self._drag_mark)
        if not ids:
            return
        x0, x1 = self._px(a), self._px(b)
        top = self._py(1.05) + RULER_H + 2
        bottom = self._py(-1.05)
        rect = QtCore.QRect(min(x0, x1), top, max(2, abs(x1 - x0)), max(10, bottom - top))
        painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QtGui.QPen(QtGui.QColor(C["success"]), 2, Qt.DashLine))
        painter.drawRoundedRect(rect, 5, 5)
        painter.setRenderHint(QtGui.QPainter.Antialiasing, False)

    def _paint_overlay(self, painter):
        if self._plot is None:
            return
        self._paint_grid(painter)
        self._paint_hover(painter)
        clip = self._clip_rect()
        if clip is not None:
            rect, onset, offset = clip
            mark = self._focused_mark()
            color = QtGui.QColor(mark.get("color") or C["accent"])
            painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
            body = QtCore.QRect(rect.left(), rect.top() + HEADER_H,
                                rect.width(), max(6, rect.height() - HEADER_H - 2))
            fill = QtGui.QColor(color)
            fill.setAlpha(58 if C["is_dark"] else 48)
            painter.setPen(Qt.NoPen)
            painter.setBrush(fill)
            painter.drawRoundedRect(body, 4, 4)
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QtGui.QPen(color, 2))
            painter.drawRoundedRect(body, 4, 4)
            header = QtCore.QRect(rect.left(), rect.top(), rect.width(), HEADER_H)
            head_fill = QtGui.QColor(color)
            head_fill.setAlpha(232)
            painter.setPen(Qt.NoPen)
            painter.setBrush(head_fill)
            painter.drawRoundedRect(header, 4, 4)
            painter.fillRect(QtCore.QRect(rect.left(), rect.top() + HEADER_H - 4,
                                          rect.width(), 4), head_fill)
            ink = QtGui.QColor(theme.on_color(color.name()))
            font = painter.font()
            font.setBold(True)
            font.setPointSizeF(max(7.5, font.pointSizeF() - 0.5))
            painter.setFont(font)
            metrics = QtGui.QFontMetrics(font)
            timing = "{:.3f} → {:.3f}".format(onset, offset)
            timing_w = metrics.horizontalAdvance(timing) + 16
            painter.setPen(ink)
            name_rect = QtCore.QRect(rect.left() + HANDLE_W + 4, rect.top(),
                                     max(0, rect.width() - timing_w - HANDLE_W - 8), HEADER_H)
            if name_rect.width() > 24:
                painter.drawText(name_rect, Qt.AlignVCenter | Qt.AlignLeft,
                                 metrics.elidedText(mark.get("label") or "фрагмент",
                                                    Qt.ElideRight, name_rect.width()))
            if rect.width() > timing_w + 40:
                painter.drawText(QtCore.QRect(rect.right() - timing_w - HANDLE_W, rect.top(),
                                              timing_w, HEADER_H),
                                 Qt.AlignVCenter | Qt.AlignRight, timing)
            for handle_x in (rect.left(), rect.right()):
                handle = QtCore.QRect(handle_x - HANDLE_W // 2, rect.top() + 1, HANDLE_W, HANDLE_H)
                painter.setPen(QtGui.QPen(color.darker(140), 1))
                painter.setBrush(QtGui.QColor(C["surface"]))
                painter.drawRoundedRect(handle, 3, 3)
                painter.setPen(QtGui.QPen(color, 1))
                cx = handle.center().x()
                painter.drawLine(cx - 1, handle.top() + 4, cx - 1, handle.bottom() - 4)
                painter.drawLine(cx + 1, handle.top() + 4, cx + 1, handle.bottom() - 4)
            painter.setRenderHint(QtGui.QPainter.Antialiasing, False)
            if self._mode in ("move", "copy"):
                self._paint_merge_ghost(painter)
            if self._mode in ("move", "copy", "left", "right"):
                self._bubble(painter, rect.center().x(), rect.bottom() - 22,
                             "{:.3f} → {:.3f}  ·  {:.3f} с".format(onset, offset, offset - onset))
        if self._mode == "create" and self._create_preview:
            a, b = self._create_preview
            if b - a >= 0.002:
                x0, x1 = self._px(a), self._px(b)
                top = self._py(1.05) + RULER_H + 2
                bottom = self._py(-1.05)
                rect = QtCore.QRect(min(x0, x1), top, max(2, abs(x1 - x0)),
                                    max(10, bottom - top))
                color = QtGui.QColor(C["success"])
                fill = QtGui.QColor(color)
                fill.setAlpha(46)
                painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
                painter.setBrush(fill)
                painter.setPen(QtGui.QPen(color, 2, Qt.DashLine))
                painter.drawRoundedRect(rect, 4, 4)
                painter.setRenderHint(QtGui.QPainter.Antialiasing, False)
                self._bubble(painter, rect.center().x(), rect.top() + 6,
                             "{:.3f} → {:.3f}  ·  {:.3f} с".format(a, b, b - a))
        if self._mode == "select":
            a, b = self._selection
            if b - a >= 0.005:
                cx = int((self._px(a) + self._px(b)) / 2)
                self._bubble(painter, cx, int(self._py(-1.05)) - 22,
                             "{:.3f} с".format(b - a), 90)
        self._paint_ruler(painter)

    def _on_range(self, *_):
        if self._plot is None:
            return
        self._timer.start()
        start, end = self.current_view()
        self.viewChanged.emit(start, end)

    def _redraw(self):
        if self._plot is None or self._data is None or self._sample_rate <= 0:
            return
        start, end = self.current_view()
        width = max(200, int(self._plot.width()))
        mins, maxs = compute_peaks(self._data, int(start * self._sample_rate),
                                   int(end * self._sample_rate), width)
        xs = np.linspace(start, end, width)
        self._curve_min.setData(xs, mins)
        self._curve_max.setData(xs, maxs)

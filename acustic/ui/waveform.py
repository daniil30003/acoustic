# -*- coding: utf-8 -*-
"""
Волна и регионы на pyqtgraph.

Виджет обёрнут в собственный класс: вся настройка поведения сосредоточена здесь.
Если pyqtgraph не установлен, вкладка остаётся рабочей: таблица интервалов
позволяет вести разметку числами.
"""

import numpy as np

from ..qt import QtWidgets, QtCore, QtGui, Qt, Signal, event_pos
from ..audio.peaks import compute_peaks

try:
    import pyqtgraph as pg
    HAVE_PYQTGRAPH = True
except Exception:
    pg = None
    HAVE_PYQTGRAPH = False

PALETTE = ["#1f6feb", "#c2410c", "#15803d", "#7c3aed", "#b91c1c",
           "#0e7490", "#a16207", "#be185d"]


def class_color(class_id):
    if not class_id:
        return "#6b7280"
    return PALETTE[sum(ord(c) for c in class_id) % len(PALETTE)]



def _set_brush(item, brush):
    if hasattr(item, "setBrush"):
        item.setBrush(brush)
    else:
        item.brush = brush
        item.update()


def _set_pen(item, pen):
    if hasattr(item, "setPen"):
        item.setPen(pen)
    else:
        item.pen = pen
        for line in getattr(item, "lines", []):
            line.setPen(pen)
        item.update()


if HAVE_PYQTGRAPH:
    pg.setConfigOptions(antialias=False, background="w", foreground="k")

    class _Plot(pg.PlotWidget):
        def __init__(self, owner):
            super().__init__()
            self._owner = owner
            self._draw_mode = False
            self._drag_origin = None

        def set_draw_mode(self, enabled):
            self._draw_mode = bool(enabled)
            self.setMouseEnabled(x=not enabled, y=False)
            self.setCursor(Qt.CrossCursor if enabled else Qt.ArrowCursor)

        def _to_time(self, event):
            point = self.plotItem.vb.mapSceneToView(self.mapToScene(event_pos(event)))
            return float(point.x())

        def mousePressEvent(self, event):
            if self._draw_mode and event.button() == Qt.LeftButton:
                self._drag_origin = self._to_time(event)
                self._owner._draw_begin(self._drag_origin)
                event.accept()
                return
            super().mousePressEvent(event)

        def mouseMoveEvent(self, event):
            if self._draw_mode and self._drag_origin is not None:
                self._owner._draw_update(self._to_time(event))
                event.accept()
                return
            super().mouseMoveEvent(event)

        def mouseReleaseEvent(self, event):
            if self._draw_mode and self._drag_origin is not None:
                self._owner._draw_finish(self._to_time(event))
                self._drag_origin = None
                event.accept()
                return
            super().mouseReleaseEvent(event)


class WaveformView(QtWidgets.QWidget):
    regionChanged = Signal(str, float, float)
    regionSelected = Signal(str)
    regionDrawn = Signal(float, float)
    seekRequested = Signal(float)
    viewChanged = Signal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._data = None
        self._sample_rate = 0
        self._duration = 0.0
        self._regions = {}
        self._meta = {}
        self._selected = None
        self._snap = None
        self._updating = False
        self._temp = None
        self._draw_mode = False

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        if not HAVE_PYQTGRAPH:
            self._plot = None
            label = QtWidgets.QLabel(
                "Для отображения волны установите pyqtgraph:\n"
                "    pip install pyqtgraph\n\n"
                "Разметка числами в таблице ниже продолжает работать.")
            label.setAlignment(Qt.AlignCenter)
            label.setWordWrap(True)
            layout.addWidget(label)
            return

        self._plot = _Plot(self)
        self._plot.setMenuEnabled(False)
        self._plot.showGrid(x=True, y=False, alpha=0.25)
        self._plot.setLabel("bottom", "Время, с")
        self._plot.setMinimumHeight(200)
        self._plot.getPlotItem().getViewBox().setMouseMode(pg.ViewBox.PanMode)
        self._plot.getPlotItem().getViewBox().enableAutoRange(axis="y", enable=False)
        self._plot.getPlotItem().getViewBox().setRange(yRange=(-1.05, 1.05), padding=0)
        layout.addWidget(self._plot, 1)

        pen = pg.mkPen("#1f6feb", width=1)
        self._curve_min = pg.PlotDataItem([], [], pen=pen)
        self._curve_max = pg.PlotDataItem([], [], pen=pen)
        self._fill = pg.FillBetweenItem(self._curve_min, self._curve_max,
                                        brush=pg.mkBrush(31, 111, 235, 70))
        self._plot.addItem(self._curve_min)
        self._plot.addItem(self._curve_max)
        self._plot.addItem(self._fill)

        self._playhead = pg.InfiniteLine(pos=0.0, angle=90, movable=False,
                                        pen=pg.mkPen("#b91c1c", width=2))
        self._plot.addItem(self._playhead, ignoreBounds=True)

        self._refresh_timer = QtCore.QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(35)
        self._refresh_timer.timeout.connect(self._redraw_curve)

        self._plot.getPlotItem().getViewBox().sigRangeChanged.connect(self._on_range_changed)
        self._plot.scene().sigMouseClicked.connect(self._on_click)

    # ---------- данные ----------

    def set_audio(self, data, sample_rate, duration):
        self._data = data
        self._sample_rate = int(sample_rate or 0)
        self._duration = float(duration or 0.0)
        if self._plot is None:
            return
        vb = self._plot.getPlotItem().getViewBox()
        vb.setLimits(xMin=0.0, xMax=max(self._duration, 0.1), minXRange=0.005)
        self.fit()

    def clear_audio(self):
        self._data = None
        self._duration = 0.0
        if self._plot is None:
            return
        self._curve_min.setData([], [])
        self._curve_max.setData([], [])
        self.set_regions([])

    def fit(self):
        if self._plot is None:
            return
        self._plot.getPlotItem().getViewBox().setRange(
            xRange=(0.0, max(self._duration, 0.1)), padding=0)
        self._redraw_curve()

    def zoom(self, factor):
        if self._plot is None:
            return
        vb = self._plot.getPlotItem().getViewBox()
        (x0, x1), _ = vb.viewRange()
        center = (x0 + x1) / 2.0
        span = max(0.005, (x1 - x0) * float(factor))
        self.set_view(center - span / 2.0, center + span / 2.0)

    def set_view(self, start, end):
        if self._plot is None:
            return
        start = max(0.0, float(start))
        end = min(max(self._duration, 0.1), float(end))
        if end - start < 0.005:
            end = start + 0.005
        self._plot.getPlotItem().getViewBox().setRange(xRange=(start, end), padding=0)

    def current_view(self):
        if self._plot is None:
            return (0.0, self._duration)
        (x0, x1), _ = self._plot.getPlotItem().getViewBox().viewRange()
        return (float(x0), float(x1))

    def focus_region(self, onset, offset):
        span = max(0.05, (offset - onset) * 1.6)
        center = (onset + offset) / 2.0
        self.set_view(center - span / 2.0, center + span / 2.0)

    # ---------- регионы ----------

    def set_regions(self, regions):
        self._meta = {r["id"]: r for r in regions}
        if self._plot is None:
            return
        self._updating = True
        try:
            for item in self._regions.values():
                self._plot.removeItem(item)
            self._regions = {}
            for r in regions:
                color = QtGui.QColor(r.get("color") or class_color(r.get("label", "")))
                brush = QtGui.QColor(color)
                brush.setAlpha(45)
                item = pg.LinearRegionItem(
                    values=(r["onset"], r["offset"]),
                    movable=True,
                    bounds=(0.0, max(self._duration, 0.1)),
                    brush=pg.mkBrush(brush),
                    pen=pg.mkPen(color, width=1),
                    swapMode="block",
                )
                item.setZValue(5)
                identifier = r["id"]
                item.sigRegionChangeFinished.connect(
                    lambda _item, ident=identifier: self._on_region_finished(ident))
                self._plot.addItem(item)
                self._regions[identifier] = item
            self.select_region(self._selected)
        finally:
            self._updating = False

    def select_region(self, identifier):
        self._selected = identifier
        if self._plot is None:
            return
        for ident, item in self._regions.items():
            meta = self._meta.get(ident, {})
            color = QtGui.QColor(meta.get("color") or class_color(meta.get("label", "")))
            selected = ident == identifier
            brush = QtGui.QColor(color)
            brush.setAlpha(85 if selected else 45)
            _set_brush(item, pg.mkBrush(brush))
            _set_pen(item, pg.mkPen(color, width=3 if selected else 1))
            item.setZValue(8 if selected else 5)
    def _on_region_finished(self, identifier):
        if self._updating:
            return
        item = self._regions.get(identifier)
        if item is None:
            return
        start, end = [float(v) for v in item.getRegion()]
        start, end = self._snapped(start), self._snapped(end)
        start = max(0.0, start)
        end = min(max(self._duration, 0.1), end)
        if end <= start:
            self.set_regions(list(self._meta.values()))
            return
        self.regionChanged.emit(identifier, start, end)

    # ---------- курсор и мышь ----------

    def set_playhead(self, seconds):
        if self._plot is None:
            return
        self._playhead.setPos(max(0.0, float(seconds)))

    def playhead(self):
        if self._plot is None:
            return 0.0
        return float(self._playhead.value())

    def set_draw_mode(self, enabled):
        self._draw_mode = bool(enabled)
        if self._plot is not None:
            self._plot.set_draw_mode(enabled)

    def set_snap(self, step):
        self._snap = float(step) if step and float(step) > 0 else None

    def _snapped(self, value):
        if self._snap:
            return round(value / self._snap) * self._snap
        return value

    def _on_click(self, event):
        if self._draw_mode or self._plot is None:
            return
        if event.button() != Qt.LeftButton:
            return
        point = self._plot.getPlotItem().getViewBox().mapSceneToView(event.scenePos())
        time = float(point.x())
        if time < 0 or time > self._duration:
            return
        for ident, meta in self._meta.items():
            if meta["onset"] <= time <= meta["offset"]:
                self.regionSelected.emit(ident)
                break
        self.seekRequested.emit(time)

    # ---------- рисование ----------

    def _draw_begin(self, time):
        if self._plot is None:
            return
        time = max(0.0, min(self._duration, self._snapped(time)))
        self._temp = pg.LinearRegionItem(values=(time, time), movable=False,
                                         brush=pg.mkBrush(21, 128, 61, 60),
                                         pen=pg.mkPen("#15803d", width=2, style=Qt.DashLine))
        self._temp.setZValue(20)
        self._plot.addItem(self._temp)
        self._draw_start = time

    def _draw_update(self, time):
        if self._temp is None:
            return
        time = max(0.0, min(self._duration, self._snapped(time)))
        self._temp.setRegion((min(self._draw_start, time), max(self._draw_start, time)))

    def _draw_finish(self, time):
        if self._temp is None:
            return
        time = max(0.0, min(self._duration, self._snapped(time)))
        start = min(self._draw_start, time)
        end = max(self._draw_start, time)
        self._plot.removeItem(self._temp)
        self._temp = None
        if end - start > 0.001:
            self.regionDrawn.emit(start, end)

    # ---------- отрисовка ----------

    def _on_range_changed(self, *_):
        if self._plot is None:
            return
        self._refresh_timer.start()
        start, end = self.current_view()
        self.viewChanged.emit(start, end)

    def _redraw_curve(self):
        if self._plot is None or self._data is None or self._sample_rate <= 0:
            return
        start, end = self.current_view()
        width = max(200, int(self._plot.width()))
        a = int(start * self._sample_rate)
        b = int(end * self._sample_rate)
        mins, maxs = compute_peaks(self._data, a, b, width)
        xs = np.linspace(start, end, width)
        self._curve_min.setData(xs, mins)
        self._curve_max.setData(xs, maxs)

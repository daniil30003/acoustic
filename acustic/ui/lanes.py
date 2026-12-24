# -*- coding: utf-8 -*-
"""
Дорожки источников, сгруппированные по классам.

Заголовок класса сворачивает и разворачивает свои дорожки.
ЛКМ по пустому месту рисует фрагмент, тело тянется, края меняют границы,
перетаскивание между дорожками меняет источник, Ctrl+ЛКМ копирует.
"""

from ..qt import QtWidgets, QtGui, QtCore, Qt, Signal
from . import theme
from .theme import C

LANE_H = 32
HEADER_W = 170
EDGE = 6
MERGE_TOL = 0.001
INDENT = 16


class LaneStack(QtWidgets.QWidget):
    markingCreated = Signal(str, float, float)
    markingChanged = Signal(str, str, float, float)
    markingCopied = Signal(str, str, float, float)
    markingSelected = Signal(str)
    markingActivated = Signal(str)
    laneClicked = Signal(str)
    activeChanged = Signal(str)
    groupToggled = Signal(str, bool)
    panDelta = Signal(float)
    zoomRequested = Signal(float)
    selectionRequested = Signal(float, float)
    seekRequested = Signal(float)
    selectionRequested = Signal(float, float)
    seekRequested = Signal(float)
    contextRequested = Signal(str, str, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._lanes = []
        self._groups = []
        self._rows = []
        self._collapsed = set()
        self._marks = {}
        self._view = (0.0, 1.0)
        self._duration = 1.0
        self._selection = (0.0, 0.0)
        self._playhead = 0.0
        self._selected = None
        self._active = None
        self._snap = None
        self._mark_mode = "drag"
        self._drag = None
        self._hover = None
        self._panning = False
        self._pan_x = 0
        self.setMouseTracking(True)
        self.setMinimumHeight(LANE_H * 4)
        theme.NOTIFIER.changed.connect(lambda *_: self.update())

    # ---------- данные ----------

    def set_lanes(self, lanes):
        self._lanes = list(lanes)
        ids = [lane["id"] for lane in self._lanes]
        if self._active not in ids:
            self._active = ids[0] if ids else None
        self._rebuild()

    def _rebuild(self):
        groups, index = [], {}
        for lane in self._lanes:
            gid = lane.get("group", "")
            if gid not in index:
                group = {"id": gid,
                         "name": lane.get("group_name") or "Без класса",
                         "color": lane.get("color") or C["muted"],
                         "lanes": []}
                index[gid] = group
                groups.append(group)
            index[gid]["lanes"].append(lane)
        self._groups = groups
        rows = []
        for group in groups:
            rows.append({"kind": "group", "group": group})
            if group["id"] not in self._collapsed:
                for lane in group["lanes"]:
                    rows.append({"kind": "lane", "lane": lane, "group": group})
        self._rows = rows
        self.setMinimumHeight(max(LANE_H * 4, LANE_H * len(rows)))
        self.updateGeometry()
        self.update()

    def set_markings(self, marks):
        self._marks = marks
        self.update()

    def set_duration(self, duration):
        self._duration = max(0.01, float(duration or 0.0))

    def set_view(self, start, end):
        self._view = (float(start), float(end))
        if start <= 0.0 and end > 0.0:
            self._duration = max(self._duration, float(end))
        self.update()

    def set_selection(self, start, end):
        self._selection = (float(start), float(end))
        self.update()

    def set_playhead(self, value):
        self._playhead = float(value)
        self.update()

    def set_selected(self, marking_id):
        self._selected = marking_id
        self.update()

    def set_active(self, lane_id):
        for group in self._groups:
            if any(lane["id"] == lane_id for lane in group["lanes"]):
                if group["id"] in self._collapsed:
                    self._collapsed.discard(group["id"])
                    self._rebuild()
                    self.groupToggled.emit(group["id"], False)
                break
        if lane_id != self._active:
            self._active = lane_id
            self.activeChanged.emit(lane_id)
        self.update()

    def active_lane(self):
        return self._active

    def lane_ids(self):
        return [lane["id"] for lane in self._lanes]

    def lane_index(self, lane_id):
        for index, row in enumerate(self._rows):
            if row["kind"] == "lane" and row["lane"]["id"] == lane_id:
                return index
            if row["kind"] == "group" and row["group"]["id"] in self._collapsed:
                if any(lane["id"] == lane_id for lane in row["group"]["lanes"]):
                    return index
        return -1

    def set_snap(self, step):
        self._snap = float(step) if step and float(step) > 0 else None

    # ---------- режим разметки ----------

    def mark_mode(self):
        """Текущий режим разметки: 'drag' (по умолчанию) или 'two_click'."""
        return self._mark_mode

    def set_mark_mode(self, mode):
        """'drag' — протяжка ЛКМ; 'two_click' — два клика.
        Неизвестные значения игнорируются (остаётся прежний)."""
        if mode in ("drag", "two_click"):
            self._mark_mode = mode

    def _snapped(self, value):
        if self._snap:
            return round(value / self._snap) * self._snap
        return value

    # ---------- группы ----------

    def is_collapsed(self, group_id):
        return group_id in self._collapsed

    def all_collapsed(self):
        return bool(self._groups) and all(g["id"] in self._collapsed for g in self._groups)

    def toggle_group(self, group_id):
        if group_id in self._collapsed:
            self._collapsed.discard(group_id)
        else:
            self._collapsed.add(group_id)
        self._rebuild()
        self.groupToggled.emit(group_id, group_id in self._collapsed)

    def collapse_all(self):
        self._collapsed = {g["id"] for g in self._groups}
        self._rebuild()
        self.groupToggled.emit("", True)

    def expand_all(self):
        self._collapsed = set()
        self._rebuild()
        self.groupToggled.emit("", False)

    def _group_marks(self, group):
        return sum(len(self._marks.get(lane["id"], [])) for lane in group["lanes"])

    # ---------- геометрия ----------

    def _time(self, x):
        start, end = self._view
        width = max(1, self.width() - HEADER_W)
        return start + (x - HEADER_W) / float(width) * (end - start)

    def _x(self, t):
        start, end = self._view
        width = max(1, self.width() - HEADER_W)
        if end <= start:
            return HEADER_W
        return HEADER_W + int((t - start) / (end - start) * width)

    def _row_at(self, y):
        index = int(y // LANE_H)
        if 0 <= index < len(self._rows):
            return self._rows[index]
        return None

    def _lane_at(self, y):
        row = self._row_at(y)
        return row["lane"] if row and row["kind"] == "lane" else None

    def _hit(self, lane_id, x):
        """Вложенный фрагмент важнее родительского: берём самый узкий."""
        best, best_key = None, None
        for index, mark in enumerate(self._marks.get(lane_id, [])):
            x0 = self._x(mark["onset"])
            x1 = max(x0 + 3, self._x(mark["offset"]))
            if not (x0 - EDGE <= x <= x1 + EDGE):
                continue
            key = (mark["offset"] - mark["onset"], -index)
            if best_key is None or key < best_key:
                best_key, best = key, (mark, x0, x1)
        if best is None:
            return None, None
        mark, x0, x1 = best
        edge_zone = min(EDGE, max(2.0, (x1 - x0) / 3.0))
        if abs(x - x0) <= edge_zone:
            return mark, "left"
        if abs(x - x1) <= edge_zone:
            return mark, "right"
        return mark, "move"

    def _clamped_range(self, drag):
        duration = max(0.01, float(self._duration))
        if drag["mode"] in ("create", "select"):
            a, b = sorted((drag["start"], drag["current"]))
            a = max(0.0, min(duration, a))
            b = max(0.0, min(duration, b))
            return a, b, drag["lane"], None
        delta = drag["current"] - drag["grab"]
        onset, offset = drag["onset"], drag["offset"]
        length = offset - onset
        if drag["mode"] == "move":
            if drag.get("copy") and drag.get("target") not in (None, drag.get("lane")):
                # при копировании в другую дорожку позиция может остаться прежней
                pass
            new_onset = max(0.0, min(max(0.0, duration - length), onset + delta))
            a, b = new_onset, min(duration, new_onset + length)
        elif drag["mode"] == "left":
            a = max(0.0, min(onset + delta, offset - 0.01))
            b = offset
        else:
            b = max(onset + 0.01, min(duration, offset + delta))
            a = onset
        lane = drag.get("target") or drag["lane"]
        ignore = None if drag.get("copy") else drag["id"]
        return a, b, lane, ignore

    def _drag_range(self):
        drag = self._drag
        if drag is None:
            return None
        return self._clamped_range(drag)

    def _preview(self):
        span = self._drag_range()
        if span is None:
            return None
        a, b, lane, ignore = span
        involved = set()
        changed = True
        while changed:
            changed = False
            for mark in self._marks.get(lane, []):
                if mark["id"] == ignore or mark["id"] in involved:
                    continue
                if mark["onset"] <= b + MERGE_TOL and mark["offset"] >= a - MERGE_TOL:
                    involved.add(mark["id"])
                    new_a, new_b = min(a, mark["onset"]), max(b, mark["offset"])
                    if new_a != a or new_b != b:
                        changed = True
                    a, b = new_a, new_b
        return a, b, lane, involved

    # ---------- мышь ----------

    def _pos(self, event):
        point = event.position() if hasattr(event, "position") else event.pos()
        return point.x(), point.y()

    def mousePressEvent(self, event):
        x, y = self._pos(event)
        if event.button() == Qt.MiddleButton:
            self._panning = True
            self._pan_x = x
            self.setCursor(Qt.ClosedHandCursor)
            return
        row = self._row_at(y)
        if row and row["kind"] == "group":
            if event.button() == Qt.LeftButton:
                self.toggle_group(row["group"]["id"])
            return
        lane = row["lane"] if row else None
        if event.button() == Qt.RightButton:
            lane_id = lane["id"] if lane is not None else ""
            mark_id = ""
            if lane is not None:
                self.set_active(lane["id"])
                if x >= HEADER_W:
                    mark, _ = self._hit(lane["id"], x)
                    if mark is not None:
                        mark_id = mark["id"]
                        self._selected = mark["id"]
                        self.markingSelected.emit(mark["id"])
            context_time = self._playhead if x < HEADER_W else self._time(x)
            self.contextRequested.emit(lane_id, mark_id, context_time)
            return
        if event.button() != Qt.LeftButton or lane is None:
            return
        if x < HEADER_W:
            self.set_active(lane["id"])
            self.laneClicked.emit(lane["id"])
            return
        self.set_active(lane["id"])
        mark, mode = self._hit(lane["id"], x)
        time = self._snapped(self._time(x))
        if mark is None:
            mode = "select" if (event.modifiers() & Qt.ShiftModifier) else "create"
            self._drag = {"mode": mode, "lane": lane["id"], "start": time, "current": time}
        else:
            self._selected = mark["id"]
            self.markingSelected.emit(mark["id"])
            self._drag = {"mode": mode, "id": mark["id"], "lane": lane["id"],
                          "target": lane["id"], "onset": mark["onset"], "offset": mark["offset"],
                          "grab": time, "current": time,
                          "copy": bool(event.modifiers() & Qt.ControlModifier) and mode == "move"}
        self.update()

    def mouseMoveEvent(self, event):
        x, y = self._pos(event)
        if self._panning:
            start, end = self._view
            width = max(1, self.width() - HEADER_W)
            delta = (x - self._pan_x) / float(width) * (end - start)
            self._pan_x = x
            self.panDelta.emit(-delta)
            return
        if self._drag is None:
            row = self._row_at(y)
            lane = self._lane_at(y)
            if row and row["kind"] == "group":
                self.setCursor(Qt.PointingHandCursor)
            elif lane is not None and x >= HEADER_W:
                mark, mode = self._hit(lane["id"], x)
                if mode in ("left", "right"):
                    self.setCursor(Qt.SizeHorCursor)
                elif mode == "move":
                    self.setCursor(Qt.OpenHandCursor)
                else:
                    self.setCursor(Qt.CrossCursor)
                self._hover = mark["id"] if mark is not None else None
                self.update()
            else:
                self.setCursor(Qt.PointingHandCursor if lane is not None else Qt.ArrowCursor)
            return
        shift = bool(event.modifiers() & Qt.ShiftModifier)
        if not (self._drag["mode"] == "move" and shift):
            self._drag["current"] = self._snapped(self._time(x))
        if self._drag["mode"] == "move":
            lane = self._lane_at(y)
            if lane is not None:
                self._drag["target"] = lane["id"]
            if shift:
                self.setCursor(Qt.SizeVerCursor)
            if self._drag.get("copy"):
                self.setCursor(Qt.DragCopyCursor)
            elif self._drag["target"] != self._drag["lane"]:
                self.setCursor(Qt.SizeAllCursor)
            else:
                self.setCursor(Qt.ClosedHandCursor)
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MiddleButton and self._panning:
            self._panning = False
            self.unsetCursor()
            return
        if self._drag is None:
            return
        drag = self._drag
        self._drag = None
        self.unsetCursor()
        if drag["mode"] in ("create", "select"):
            a, b, _lane, _ignore = self._clamped_range(drag)
            if b - a < 0.01:
                self.seekRequested.emit(a)
            elif drag["mode"] == "select":
                self.selectionRequested.emit(a, b)
            else:
                self.markingCreated.emit(drag["lane"], round(a, 4), round(b, 4))
        else:
            onset, offset, lane, _ignore = self._clamped_range(drag)
            changed = (abs(onset - drag["onset"]) > 1e-6 or
                       abs(offset - drag["offset"]) > 1e-6 or
                       lane != drag.get("lane"))
            if offset - onset >= 0.01 and changed:
                if drag.get("copy"):
                    self.markingCopied.emit(drag["id"], lane, round(onset, 4), round(offset, 4))
                else:
                    self.markingChanged.emit(drag["id"], lane, round(onset, 4), round(offset, 4))
        self.update()

    def mouseDoubleClickEvent(self, event):
        x, y = self._pos(event)
        lane = self._lane_at(y)
        if lane is None or x < HEADER_W:
            return
        mark, _ = self._hit(lane["id"], x)
        if mark is not None:
            self.markingActivated.emit(mark["id"])

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if event.modifiers() & Qt.ControlModifier:
            self.zoomRequested.emit(0.85 if delta > 0 else 1.0 / 0.85)
            event.accept()
            return
        if event.modifiers() & Qt.ShiftModifier:
            start, end = self._view
            self.panDelta.emit(-(end - start) * 0.18 * (1 if delta > 0 else -1))
            event.accept()
            return
        event.ignore()

    # ---------- отрисовка ----------

    def _paint_group(self, painter, row, y):
        group = row["group"]
        color = QtGui.QColor(group["color"])
        collapsed = group["id"] in self._collapsed
        rect = QtCore.QRect(0, y, self.width(), LANE_H)
        painter.fillRect(rect, QtGui.QColor(C["lane_head"]))
        tint = QtGui.QColor(color)
        tint.setAlpha(30)
        painter.fillRect(rect, tint)
        painter.fillRect(QtCore.QRect(0, y, 5, LANE_H), color)

        painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QtGui.QColor(C["muted"]))
        cx, cy = 16, y + LANE_H // 2
        if collapsed:
            triangle = QtGui.QPolygon([QtCore.QPoint(cx - 3, cy - 5),
                                       QtCore.QPoint(cx - 3, cy + 5),
                                       QtCore.QPoint(cx + 4, cy)])
        else:
            triangle = QtGui.QPolygon([QtCore.QPoint(cx - 5, cy - 3),
                                       QtCore.QPoint(cx + 5, cy - 3),
                                       QtCore.QPoint(cx, cy + 4)])
        painter.drawPolygon(triangle)
        painter.setRenderHint(QtGui.QPainter.Antialiasing, False)

        font = painter.font()
        font.setBold(True)
        painter.setFont(font)
        metrics = QtGui.QFontMetrics(font)
        total = self._group_marks(group)
        badge_text = str(total)
        badge_w = metrics.horizontalAdvance(badge_text) + 16
        title = group["name"]
        if collapsed:
            title += "  ({})".format(len(group["lanes"]))
        name_rect = QtCore.QRect(28, y, HEADER_W - badge_w - 36, LANE_H)
        painter.setPen(QtGui.QColor(C["text"]))
        painter.drawText(name_rect, Qt.AlignVCenter | Qt.AlignLeft,
                         metrics.elidedText(title, Qt.ElideRight, name_rect.width()))

        badge = QtCore.QRect(HEADER_W - badge_w - 8, y + 8, badge_w, LANE_H - 16)
        painter.setPen(Qt.NoPen)
        painter.setBrush(color if total else QtGui.QColor(C["border_strong"]))
        painter.drawRoundedRect(badge, 7, 7)
        painter.setPen(QtGui.QColor(theme.on_color(color.name()) if total else C["muted"]))
        painter.drawText(badge, Qt.AlignCenter, badge_text)

        painter.setPen(QtGui.QColor(C["lane_line"]))
        painter.drawLine(0, y + LANE_H - 1, self.width(), y + LANE_H - 1)

    def _paint_lane(self, painter, row, y, index):
        lane = row["lane"]
        color = QtGui.QColor(lane["color"])
        active = lane["id"] == self._active
        marks = self._marks.get(lane["id"], [])
        drag = self._drag
        is_target = bool(drag and drag.get("target") == lane["id"]
                         and drag.get("mode") == "move")
        preview = self._preview()
        sel_a, sel_b = self._selection

        header = QtCore.QRect(0, y, HEADER_W, LANE_H)
        painter.fillRect(header, QtGui.QColor(C["lane_head"] if active else C["lane_even"]))
        if active:
            tint = QtGui.QColor(color)
            tint.setAlpha(38)
            painter.fillRect(header, tint)
        painter.fillRect(QtCore.QRect(INDENT, y + 6, 3, LANE_H - 12), color)
        if index < 9:
            painter.setPen(QtGui.QColor(C["faint"]))
            painter.drawText(QtCore.QRect(INDENT + 6, y, 16, LANE_H),
                             Qt.AlignVCenter | Qt.AlignLeft, str(index + 1))

        font = painter.font()
        font.setBold(active)
        painter.setFont(font)
        metrics = QtGui.QFontMetrics(font)
        painter.setPen(QtGui.QColor(C["text"] if active else C["muted"]))
        count_text = str(len(marks))
        count_w = metrics.horizontalAdvance(count_text) + 16
        name_rect = QtCore.QRect(INDENT + 24, y, HEADER_W - count_w - INDENT - 38, LANE_H)
        painter.drawText(name_rect, Qt.AlignVCenter | Qt.AlignLeft,
                         metrics.elidedText(lane["name"], Qt.ElideRight, name_rect.width()))
        badge = QtCore.QRect(HEADER_W - count_w - 8, y + 8, count_w, LANE_H - 16)
        painter.setPen(Qt.NoPen)
        painter.setBrush(color if marks else QtGui.QColor(C["border_strong"]))
        painter.drawRoundedRect(badge, 7, 7)
        painter.setPen(QtGui.QColor(theme.on_color(color.name()) if marks else C["muted"]))
        painter.drawText(badge, Qt.AlignCenter, count_text)

        body = QtCore.QRect(HEADER_W, y, self.width() - HEADER_W, LANE_H)
        painter.fillRect(body, QtGui.QColor(C["lane_even"] if index % 2 == 0 else C["lane_odd"]))
        # Метки, выделение и предпросмотр рисуем только в теле дорожки,
        # чтобы при зуме/панораме они не закрашивали заголовок.
        painter.save()
        painter.setClipRect(body)
        if is_target and drag.get("lane") != lane["id"]:
            tint = QtGui.QColor(C["accent"])
            tint.setAlpha(26)
            painter.fillRect(body, tint)
        if sel_b > sel_a:
            band_color = QtGui.QColor(C["accent"])
            band_color.setAlpha(int(C["sel_alpha"]))
            painter.fillRect(QtCore.QRect(self._x(sel_a), y,
                                          max(1, self._x(sel_b) - self._x(sel_a)), LANE_H),
                             band_color)

        involved = preview[3] if preview and preview[2] == lane["id"] else set()
        ordered = sorted(marks, key=lambda m: (-(m["offset"] - m["onset"]), m["onset"]))
        for mark in ordered:
            x0 = self._x(mark["onset"])
            x1 = max(x0 + 3, self._x(mark["offset"]))
            selected = mark["id"] == self._selected
            lift = 3 if active else 5
            rect = QtCore.QRect(x0, y + lift, x1 - x0, LANE_H - lift * 2)
            faded = bool(drag and drag.get("id") == mark["id"]
                         and (drag.get("copy") or drag.get("target") != drag.get("lane")))
            fill = QtGui.QColor(color)
            fill.setAlpha(70 if faded else
                          int(C["lane_sel"] if selected else
                              (C["lane_active"] if active else C["lane_idle"])))
            painter.setPen(Qt.NoPen)
            painter.setBrush(fill)
            painter.drawRoundedRect(rect, 3, 3)
            if mark["id"] in involved:
                painter.setBrush(Qt.NoBrush)
                painter.setPen(QtGui.QPen(QtGui.QColor(C["surface"]), 2, Qt.DashLine))
                painter.drawRoundedRect(rect, 3, 3)
            hovered = mark["id"] == self._hover
            painter.setPen(QtGui.QPen(color.darker(150) if not C["is_dark"]
                                      else color.lighter(130),
                                      3 if hovered else (2 if selected else 1)))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(rect, 3, 3)
            if rect.width() > 52:
                painter.setPen(QtGui.QColor(theme.on_color(color.name())))
                painter.drawText(rect, Qt.AlignCenter,
                                 "{:.2f}".format(mark["offset"] - mark["onset"]))

        if preview and preview[2] == lane["id"]:
            a, b, _lane, involved = preview
            rect = QtCore.QRect(self._x(a), y + 2,
                                max(2, self._x(b) - self._x(a)), LANE_H - 4)
            ghost = QtGui.QColor(C["success"])
            ghost.setAlpha(52)
            painter.setBrush(ghost)
            painter.setPen(QtGui.QPen(QtGui.QColor(C["success"]), 2, Qt.DashLine))
            painter.drawRoundedRect(rect, 4, 4)
            label = ""
            if drag and drag.get("copy"):
                label = "копия"
            elif drag and drag.get("mode") == "move" and drag.get("lane") != lane["id"]:
                label = "→ " + lane["name"]
            if label and rect.width() > 80:
                painter.setPen(QtGui.QColor(C["success"]))
                painter.drawText(rect, Qt.AlignCenter,
                                 metrics.elidedText(label, Qt.ElideRight, rect.width() - 8))
        painter.restore()

        painter.setPen(QtGui.QColor(C["lane_line"]))
        painter.drawLine(0, y + LANE_H - 1, self.width(), y + LANE_H - 1)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), QtGui.QColor(C["lane_even"]))

        if not self._rows:
            painter.setPen(QtGui.QColor(C["muted"]))
            painter.drawText(self.rect(), Qt.AlignCenter, "Нет источников")
            painter.end()
            return

        ids = self.lane_ids()
        for index, row in enumerate(self._rows):
            y = index * LANE_H
            if row["kind"] == "group":
                self._paint_group(painter, row, y)
            else:
                lane_id = row["lane"]["id"]
                stable_index = ids.index(lane_id) if lane_id in ids else 0
                self._paint_lane(painter, row, y, stable_index)

        painter.setPen(QtGui.QColor(C["border"]))
        painter.drawLine(HEADER_W, 0, HEADER_W, self.height())
        painter.setPen(QtGui.QPen(QtGui.QColor(C["playhead"]), 2))
        px = self._x(self._playhead)
        painter.drawLine(px, 0, px, self.height())
        painter.end()

    def sizeHint(self):
        return QtCore.QSize(820, max(LANE_H * 4, LANE_H * len(self._rows)))

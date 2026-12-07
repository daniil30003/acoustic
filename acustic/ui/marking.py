# -*- coding: utf-8 -*-
"""Вкладка «Записи и разметка»: WAV, волна, полоса разметки, таблица отметок."""

from ..qt import QtWidgets, QtGui, Qt, QtCore, Signal, QShortcut
from ..audio.wavio import read_wav, WavReadError
from ..audio.segment import energy_intervals
from .waveform import WaveformView, class_color, HAVE_PYQTGRAPH


def _editing_focus():
    widget = QtWidgets.QApplication.focusWidget()
    return isinstance(widget, (QtWidgets.QLineEdit, QtWidgets.QPlainTextEdit,
                               QtWidgets.QTextEdit, QtWidgets.QAbstractSpinBox,
                               QtWidgets.QComboBox))


class MarkingLane(QtWidgets.QWidget):
    blockClicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(40)
        self._items = []
        self._duration = 0.0
        self._selected = None
        self._playhead = 0.0

    def set_data(self, items, duration):
        self._items = items
        self._duration = float(duration or 0.0)
        self.update()

    def set_selected(self, identifier):
        self._selected = identifier
        self.update()

    def set_playhead(self, seconds):
        self._playhead = float(seconds)
        self.update()

    def _x(self, t):
        if self._duration <= 0:
            return 0
        return int(t / self._duration * self.width())

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.fillRect(self.rect(), QtGui.QColor(245, 245, 247))
        painter.setPen(QtGui.QPen(QtGui.QColor(210, 210, 216), 1))
        painter.drawLine(0, self.height() - 1, self.width(), self.height() - 1)
        if self._duration <= 0:
            painter.end()
            return
        for item in self._items:
            x0 = self._x(item["onset"])
            x1 = max(x0 + 2, self._x(item["offset"]))
            color = QtGui.QColor(item["color"])
            rect = QtCore.QRect(x0, 6, x1 - x0, self.height() - 14)
            painter.setBrush(QtGui.QBrush(color.lighter(130) if item["id"] == self._selected else color))
            painter.setPen(QtGui.QPen(color.darker(140), 2 if item["id"] == self._selected else 1))
            painter.drawRoundedRect(rect, 4, 4)
            if rect.width() > 46:
                painter.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255), 1))
                painter.drawText(rect, Qt.AlignCenter, item["label"])
        px = self._x(self._playhead)
        painter.setPen(QtGui.QPen(QtGui.QColor(185, 28, 28), 2))
        painter.drawLine(px, 0, px, self.height())
        painter.end()

    def mousePressEvent(self, event):
        if self._duration <= 0:
            return
        t = event.position().x() / max(1, self.width()) * self._duration
        for item in reversed(self._items):
            if item["onset"] <= t <= item["offset"]:
                self.blockClicked.emit(item["id"])
                return
        super().mousePressEvent(event)


class MarkingTab(QtWidgets.QWidget):
    COLUMNS = ["Начало, с", "Конец, с", "Длит., с", "Представитель", "Увер.", "Источник", "Заметка"]

    def __init__(self, controller, player, changed_callback, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.player = player
        self.changed_callback = changed_callback
        self._loading = False
        self._syncing = False
        self._audio = None
        self._audio_key = None
        self._recording_id = None
        self._playhead = 0.0
        self._scroll_guard = False
        self._build_ui()
        self._build_shortcuts()
        self.player.positionChanged.connect(self._on_position)
        self.player.playingChanged.connect(lambda *_: self._update_controls())
        self.player.errorOccurred.connect(lambda text: self.hint.setText("Звук: " + text))
        self.refresh()

    def _build_ui(self):
        root = QtWidgets.QVBoxLayout(self)

        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("Запись:"))
        self.recording_combo = QtWidgets.QComboBox()
        self.recording_combo.setMinimumWidth(260)
        top.addWidget(self.recording_combo)
        self.btn_add_wav = QtWidgets.QPushButton("Добавить WAV…")
        self.btn_del_rec = QtWidgets.QPushButton("Удалить запись")
        top.addWidget(self.btn_add_wav)
        top.addWidget(self.btn_del_rec)
        top.addWidget(QtWidgets.QLabel("Представитель:"))
        self.rep_combo = QtWidgets.QComboBox()
        self.rep_combo.setMinimumWidth(220)
        top.addWidget(self.rep_combo)
        top.addStretch(1)
        root.addLayout(top)

        self.info_label = QtWidgets.QLabel("")
        self.info_label.setWordWrap(True)
        root.addWidget(self.info_label)

        transport = QtWidgets.QHBoxLayout()
        self.btn_play = QtWidgets.QPushButton("Играть")
        self.btn_stop = QtWidgets.QPushButton("Стоп")
        self.btn_play_region = QtWidgets.QPushButton("Играть отметку")
        self.loop_check = QtWidgets.QCheckBox("Зациклить")
        self.time_label = QtWidgets.QLabel("0.000 / 0.000 с")
        self.time_label.setMinimumWidth(150)
        self.btn_undo = QtWidgets.QPushButton("Отменить")
        self.btn_redo = QtWidgets.QPushButton("Повторить")
        self.btn_add_mark = QtWidgets.QPushButton("Добавить отметку")
        self.btn_del_mark = QtWidgets.QPushButton("Удалить отметку")
        for widget in (self.btn_play, self.btn_stop, self.btn_play_region, self.loop_check,
                       self.time_label, self.btn_undo, self.btn_redo,
                       self.btn_add_mark, self.btn_del_mark):
            transport.addWidget(widget)
        transport.addStretch(1)
        root.addLayout(transport)

        viewbar = QtWidgets.QHBoxLayout()
        self.btn_fit = QtWidgets.QPushButton("Вписать")
        self.btn_zoom_in = QtWidgets.QPushButton("Приблизить")
        self.btn_zoom_out = QtWidgets.QPushButton("Отдалить")
        self.draw_check = QtWidgets.QCheckBox("Рисовать мышью")
        self.snap_check = QtWidgets.QCheckBox("Привязка")
        self.snap_spin = QtWidgets.QDoubleSpinBox()
        self.snap_spin.setRange(0.001, 1.0)
        self.snap_spin.setDecimals(3)
        self.snap_spin.setValue(0.010)
        self.snap_spin.setSuffix(" с")
        for widget in (self.btn_fit, self.btn_zoom_in, self.btn_zoom_out,
                       self.draw_check, self.snap_check, self.snap_spin):
            viewbar.addWidget(widget)
        self.backend_label = QtWidgets.QLabel("")
        viewbar.addWidget(self.backend_label)
        viewbar.addStretch(1)
        root.addLayout(viewbar)

        self.wave = WaveformView()
        root.addWidget(self.wave, 1)
        self.lane = MarkingLane()
        root.addWidget(self.lane)
        self.scroll = QtWidgets.QScrollBar(Qt.Horizontal)
        root.addWidget(self.scroll)

        auto = QtWidgets.QHBoxLayout()
        auto.addWidget(QtWidgets.QLabel("Авто-разметка для текущего представителя: порог"))
        self.threshold_spin = QtWidgets.QDoubleSpinBox()
        self.threshold_spin.setRange(0.005, 0.90)
        self.threshold_spin.setDecimals(3)
        self.threshold_spin.setValue(0.060)
        auto.addWidget(self.threshold_spin)
        auto.addWidget(QtWidgets.QLabel("мин. длит."))
        self.min_dur_spin = QtWidgets.QDoubleSpinBox()
        self.min_dur_spin.setRange(0.02, 5.0)
        self.min_dur_spin.setDecimals(2)
        self.min_dur_spin.setValue(0.12)
        self.min_dur_spin.setSuffix(" с")
        auto.addWidget(self.min_dur_spin)
        auto.addWidget(QtWidgets.QLabel("мин. пауза"))
        self.min_gap_spin = QtWidgets.QDoubleSpinBox()
        self.min_gap_spin.setRange(0.0, 3.0)
        self.min_gap_spin.setDecimals(2)
        self.min_gap_spin.setValue(0.10)
        self.min_gap_spin.setSuffix(" с")
        auto.addWidget(self.min_gap_spin)
        self.replace_check = QtWidgets.QCheckBox("заменить разметку представителя в записи")
        auto.addWidget(self.replace_check)
        self.btn_auto = QtWidgets.QPushButton("Найти интервалы")
        self.btn_clear = QtWidgets.QPushButton("Очистить разметку записи")
        auto.addWidget(self.btn_auto)
        auto.addWidget(self.btn_clear)
        auto.addStretch(1)
        root.addLayout(auto)

        self.table = QtWidgets.QTableWidget()
        self.table.setColumnCount(len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.table.setMinimumHeight(160)
        self.table.horizontalHeader().setStretchLastSection(True)
        root.addWidget(self.table)

        self.hint = QtWidgets.QLabel("")
        self.hint.setWordWrap(True)
        root.addWidget(self.hint)

        self.recording_combo.currentIndexChanged.connect(self._on_recording_changed)
        self.btn_add_wav.clicked.connect(self.add_wav)
        self.btn_del_rec.clicked.connect(self.delete_recording)
        self.btn_play.clicked.connect(self.play_from_playhead)
        self.btn_stop.clicked.connect(self.player.stop)
        self.btn_play_region.clicked.connect(self.play_marking)
        self.btn_undo.clicked.connect(self.undo)
        self.btn_redo.clicked.connect(self.redo)
        self.btn_add_mark.clicked.connect(self.add_marking)
        self.btn_del_mark.clicked.connect(self.delete_selected)
        self.btn_fit.clicked.connect(lambda: self.wave.fit())
        self.btn_zoom_in.clicked.connect(lambda: self.wave.zoom(0.6))
        self.btn_zoom_out.clicked.connect(lambda: self.wave.zoom(1.6))
        self.draw_check.toggled.connect(self.wave.set_draw_mode)
        self.snap_check.toggled.connect(self._apply_snap)
        self.snap_spin.valueChanged.connect(self._apply_snap)
        self.btn_auto.clicked.connect(self.auto_markings)
        self.btn_clear.clicked.connect(self.clear_markings)
        self.lane.blockClicked.connect(self._on_lane_clicked)

        self.table.itemChanged.connect(self._on_item_changed)
        self.table.itemSelectionChanged.connect(self._on_table_selection)
        self.table.itemDoubleClicked.connect(self._on_table_double_click)

        self.wave.regionChanged.connect(self._on_region_changed)
        self.wave.regionSelected.connect(self._on_region_selected)
        self.wave.regionDrawn.connect(self._on_region_drawn)
        self.wave.seekRequested.connect(self._on_seek)
        self.wave.viewChanged.connect(self._on_view_changed)
        self.scroll.valueChanged.connect(self._on_scroll)
        self.snap_check.setChecked(True)
        self._apply_snap()

    def _build_shortcuts(self):
        def bind(sequence, handler):
            shortcut = QShortcut(QtGui.QKeySequence(sequence), self)
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(handler)

        bind("Space", lambda: None if _editing_focus() else self.play_from_playhead())
        bind("P", lambda: None if _editing_focus() else self.play_marking())
        bind("Delete", lambda: None if _editing_focus() else self.delete_selected())
        bind("Ctrl+Z", self.undo)
        bind("Ctrl+Y", self.redo)
        bind("F", lambda: self.wave.fit())
        bind("Right", lambda: self._select_step(1))
        bind("Left", lambda: self._select_step(-1))
        bind("Shift+Right", lambda: self._nudge(0.01))
        bind("Shift+Left", lambda: self._nudge(-0.01))

    # ---------- данные ----------

    def _recording(self):
        if not self.controller.is_open or not self._recording_id:
            return None
        return self.controller.project.find_recording(self._recording_id)

    def _markings(self):
        if not self._recording():
            return []
        return self.controller.project.markings_of(self._recording_id)

    def _selected_ids(self):
        ids = []
        for item in self.table.selectedItems():
            if item.column() == 0:
                value = item.data(Qt.UserRole)
                if value and value not in ids:
                    ids.append(value)
        return ids

    def refresh(self):
        self._loading = True
        try:
            self._reload_combos()
            self._load_audio_if_needed()
            self._reload_table()
            self._reload_visual()
            self._update_controls()
            self._update_hint()
        finally:
            self._loading = False

    def _reload_combos(self):
        current_rec = self._recording_id
        current_rep = self.rep_combo.currentData()
        self.recording_combo.blockSignals(True)
        self.recording_combo.clear()
        self.rep_combo.blockSignals(True)
        self.rep_combo.clear()
        if self.controller.is_open:
            project = self.controller.project
            for rec in project.recordings:
                self.recording_combo.addItem("{}  ({:.2f} с)".format(rec.id, rec.duration_s), rec.id)
            for rep in project.representatives:
                cls = project.find_class(rep.class_id)
                self.rep_combo.addItem("{} — {}".format(rep.name, cls.name if cls else rep.class_id), rep.id)
        idx = self.recording_combo.findData(current_rec)
        if idx < 0 and self.recording_combo.count():
            idx = 0
        if idx >= 0:
            self.recording_combo.setCurrentIndex(idx)
            self._recording_id = self.recording_combo.itemData(idx)
        else:
            self._recording_id = None
        ridx = self.rep_combo.findData(current_rep)
        if ridx < 0 and self.rep_combo.count():
            ridx = 0
        if ridx >= 0:
            self.rep_combo.setCurrentIndex(ridx)
        self.recording_combo.blockSignals(False)
        self.rep_combo.blockSignals(False)

    def _load_audio_if_needed(self):
        rec = self._recording()
        if rec is None:
            self._audio = None
            self._audio_key = None
            self.wave.clear_audio()
            self.info_label.setText("Нет записей. Добавьте WAV, чтобы начать разметку.")
            return
        key = self.controller.recording_signature(rec)
        if key == self._audio_key:
            return
        self._audio_key = key
        self._audio = None
        path = self.controller.resolve_recording_path(rec)
        try:
            self._audio = read_wav(path)
        except WavReadError as exc:
            self.info_label.setText("Файл: {} — {}".format(rec.file, exc))
            self.wave.clear_audio()
            return
        if abs(float(rec.duration_s or 0.0) - self._audio.duration) > 0.02 and self._audio.duration > 0:
            rec.duration_s = round(self._audio.duration, 6)
            rec.sample_rate = self._audio.sample_rate
        self.wave.set_audio(self._audio.data, self._audio.sample_rate, self._audio.duration)
        self._playhead = 0.0
        self.wave.set_playhead(0.0)
        self.info_label.setText("Файл: {}   |   {:.3f} с   |   {} Гц".format(
            rec.file, self._audio.duration, self._audio.sample_rate))
        self._update_time_label()

    def _reload_table(self):
        rows = self._markings()
        project = self.controller.project if self.controller.is_open else None
        self.table.blockSignals(True)
        self.table.setRowCount(len(rows))
        for row, mark in enumerate(rows):
            rep = project.find_representative(mark.representative_id) if project else None
            values = ["{:.3f}".format(mark.onset), "{:.3f}".format(mark.offset),
                      "{:.3f}".format(mark.length), rep.name if rep else mark.representative_id,
                      "{:.2f}".format(mark.confidence), mark.source, mark.note]
            for col, value in enumerate(values):
                if col == 3:
                    continue
                item = QtWidgets.QTableWidgetItem(str(value))
                if col in (2, 5):
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                    item.setBackground(QtGui.QColor(245, 245, 245))
                if col == 0:
                    item.setData(Qt.UserRole, mark.id)
                self.table.setItem(row, col, item)
            combo = QtWidgets.QComboBox()
            if project:
                for rep in project.representatives:
                    combo.addItem(rep.name, rep.id)
            index = combo.findData(mark.representative_id)
            if index >= 0:
                combo.setCurrentIndex(index)
            combo.currentIndexChanged.connect(
                lambda _i, ident=mark.id, widget=combo: self._on_rep_combo(ident, widget))
            self.table.setCellWidget(row, 3, combo)
        self.table.blockSignals(False)
        self.table.resizeColumnsToContents()

    def _reload_visual(self):
        project = self.controller.project if self.controller.is_open else None
        regions = []
        lane_items = []
        for mark in self._markings():
            rep = project.find_representative(mark.representative_id) if project else None
            color = class_color(rep.class_id if rep else "")
            regions.append({"id": mark.id, "onset": mark.onset, "offset": mark.offset,
                            "label": rep.class_id if rep else "", "color": color})
            lane_items.append({"id": mark.id, "onset": mark.onset, "offset": mark.offset,
                               "label": rep.name if rep else mark.representative_id,
                               "color": color})
        self.wave.set_regions(regions)
        self.lane.set_data(lane_items, self._audio.duration if self._audio else 0.0)

    def _update_controls(self):
        opened = self.controller.is_open
        has_rec = self._recording() is not None
        has_audio = self._audio is not None
        has_rep = self.rep_combo.currentData() is not None
        selected = bool(self._selected_ids())
        sound = self.player.available

        self.btn_add_wav.setEnabled(opened)
        self.btn_del_rec.setEnabled(opened and has_rec)
        self.recording_combo.setEnabled(opened and self.recording_combo.count() > 0)
        self.rep_combo.setEnabled(opened and has_rep)
        self.btn_play.setEnabled(has_audio and sound)
        self.btn_stop.setEnabled(sound)
        self.btn_play_region.setEnabled(has_audio and sound and selected)
        self.btn_add_mark.setEnabled(has_rec and has_rep)
        self.btn_del_mark.setEnabled(has_rec and selected)
        self.btn_auto.setEnabled(has_audio and has_rep)
        self.btn_clear.setEnabled(has_rec and bool(self._markings()))
        self.btn_undo.setEnabled(self.controller.can_undo)
        self.btn_redo.setEnabled(self.controller.can_redo)
        for widget in (self.btn_fit, self.btn_zoom_in, self.btn_zoom_out,
                       self.draw_check, self.snap_check, self.snap_spin):
            widget.setEnabled(has_audio and HAVE_PYQTGRAPH)
        self.scroll.setEnabled(has_audio and HAVE_PYQTGRAPH)
        self.table.setEnabled(has_rec)
        if not sound:
            self.backend_label.setText("Звук недоступен")
            self.backend_label.setToolTip(self.player.error_text or "нет аудио-бэкенда")
        else:
            self.backend_label.setText("Звук: " + self.player.backend_name)
            self.backend_label.setToolTip("")

    def _update_hint(self):
        if not self.controller.is_open:
            self.hint.setText("Откройте или создайте проект.")
            return
        rows = self._markings()
        self.hint.setText(
            "Отметок в записи: {}   |   размечено {:.3f} с   |   "
            "Пробел — играть, P — отметка, Del — удалить, Ctrl+Z — отменить, "
            "стрелки — выбор, Shift+стрелки — сдвиг, F — вписать.".format(
                len(rows), sum(m.length for m in rows)))

    def _update_time_label(self):
        duration = self._audio.duration if self._audio else 0.0
        self.time_label.setText("{:.3f} / {:.3f} с".format(self._playhead, duration))

    # ---------- обработчики ----------

    def _on_recording_changed(self, *_):
        self.player.stop()
        self._recording_id = self.recording_combo.currentData()
        self._audio_key = None
        self.refresh()

    def _apply_snap(self, *_):
        self.wave.set_snap(self.snap_spin.value() if self.snap_check.isChecked() else None)

    def add_wav(self):
        paths, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self, "Выберите WAV-файлы", "", "WAV (*.wav);;Все файлы (*)")
        if not paths:
            return
        added, errors = 0, []
        created = []
        had_reps = bool(self.controller.project.representatives)
        for path in paths:
            try:
                created.append(self.controller.add_recording_from_file(path))
                added += 1
            except Exception as exc:
                errors.append("{}: {}".format(Path_name(path), exc))
        if created and not had_reps:
            for rec in created:
                stem = rec.note.split("|")[0].strip() or rec.id
                self.controller.add_representative(
                    stem, "unassigned",
                    note="создан автоматически при добавлении WAV")
        self.changed_callback()
        text = "Добавлено записей: {}".format(added)
        if errors:
            text += "\n\nОшибки:\n" + "\n".join(errors[:10])
        QtWidgets.QMessageBox.information(self, "Добавление WAV", text)

    def delete_recording(self):
        rec = self._recording()
        if rec is None:
            return
        count = len(self._markings())
        answer = QtWidgets.QMessageBox.question(
            self, "Удаление записи",
            "Удалить запись {} и её разметку ({} отметок)?".format(rec.id, count),
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No)
        if answer != QtWidgets.QMessageBox.Yes:
            return
        self.controller.delete_recordings([rec.id])
        self._recording_id = None
        self._audio_key = None
        self.changed_callback()

    def _on_item_changed(self, item):
        if self._loading:
            return
        head = self.table.item(item.row(), 0)
        if head is None:
            return
        identifier = head.data(Qt.UserRole)
        try:
            if item.column() == 0:
                self.controller.update_marking(identifier, onset=float(item.text().replace(",", ".")))
            elif item.column() == 1:
                self.controller.update_marking(identifier, offset=float(item.text().replace(",", ".")))
            elif item.column() == 4:
                self.controller.update_marking(identifier, confidence=float(item.text().replace(",", ".")))
            elif item.column() == 6:
                self.controller.update_marking(identifier, note=item.text())
            else:
                return
        except Exception as exc:
            self.hint.setText(str(exc))
        self.changed_callback()

    def _on_rep_combo(self, identifier, widget):
        if self._loading:
            return
        try:
            self.controller.update_marking(identifier, representative_id=widget.currentData())
        except Exception as exc:
            self.hint.setText(str(exc))
        self.changed_callback()

    def _on_table_selection(self):
        if self._loading or self._syncing:
            return
        ids = self._selected_ids()
        self.wave.select_region(ids[0] if ids else None)
        self.lane.set_selected(ids[0] if ids else None)
        self._update_controls()

    def _on_table_double_click(self, item):
        head = self.table.item(item.row(), 0)
        mark = self.controller.project.find_marking(head.data(Qt.UserRole)) if head else None
        if mark is not None:
            self.wave.focus_region(mark.onset, mark.offset)

    def _on_lane_clicked(self, identifier):
        self._syncing = True
        try:
            for row in range(self.table.rowCount()):
                head = self.table.item(row, 0)
                if head is not None and head.data(Qt.UserRole) == identifier:
                    self.table.selectRow(row)
                    break
        finally:
            self._syncing = False
        self.wave.select_region(identifier)
        self.lane.set_selected(identifier)

    def _on_region_changed(self, identifier, onset, offset):
        try:
            self.controller.update_marking(identifier, onset=onset, offset=offset)
        except Exception as exc:
            self.hint.setText(str(exc))
        self.changed_callback()

    def _on_region_selected(self, identifier):
        self._on_lane_clicked(identifier)

    def _on_region_drawn(self, onset, offset):
        rec = self._recording()
        rep_id = self.rep_combo.currentData()
        if rec is None or rep_id is None:
            self.hint.setText("Выберите запись и представителя перед рисованием.")
            return
        try:
            self.controller.add_marking(rec.id, rep_id, onset, offset)
        except Exception as exc:
            self.hint.setText(str(exc))
        self.changed_callback()

    def _on_seek(self, time):
        self._playhead = time
        self.wave.set_playhead(time)
        self.lane.set_playhead(time)
        self._update_time_label()
        if self.player.playing:
            self.play_from_playhead()

    def _on_view_changed(self, start, end):
        if self._audio is None or self._scroll_guard:
            return
        duration = max(self._audio.duration, 0.001)
        span = max(0.001, end - start)
        self._scroll_guard = True
        try:
            self.scroll.setRange(0, max(0, int((duration - span) * 1000)))
            self.scroll.setPageStep(int(span * 1000))
            self.scroll.setValue(int(start * 1000))
        finally:
            self._scroll_guard = False

    def _on_scroll(self, value):
        if self._scroll_guard or self._audio is None:
            return
        start, end = self.wave.current_view()
        self._scroll_guard = True
        try:
            self.wave.set_view(value / 1000.0, value / 1000.0 + (end - start))
        finally:
            self._scroll_guard = False

    def _on_position(self, position):
        self._playhead = position
        self.wave.set_playhead(position)
        self.lane.set_playhead(position)
        self._update_time_label()

    # ---------- действия ----------

    def play_from_playhead(self):
        rec = self._recording()
        if rec is None or self._audio is None:
            return
        if self.player.playing:
            self.player.stop()
            return
        self.player.play(self.controller.resolve_recording_path(rec), start=self._playhead)

    def play_marking(self):
        ids = self._selected_ids()
        rec = self._recording()
        if not ids or rec is None:
            return
        mark = self.controller.project.find_marking(ids[0])
        if mark is None:
            return
        self._playhead = mark.onset
        self.wave.set_playhead(mark.onset)
        self.lane.set_playhead(mark.onset)
        self.player.play(self.controller.resolve_recording_path(rec),
                         start=mark.onset, end=mark.offset, loop=self.loop_check.isChecked())

    def add_marking(self):
        rec = self._recording()
        rep_id = self.rep_combo.currentData()
        if rec is None or rep_id is None:
            return
        duration = self._audio.duration if self._audio else float(rec.duration_s or 1.0)
        start = min(max(0.0, self._playhead), max(0.0, duration - 0.05))
        end = min(duration, start + 0.5)
        try:
            self.controller.add_marking(rec.id, rep_id, start, end)
        except Exception as exc:
            self.hint.setText(str(exc))
        self.changed_callback()

    def delete_selected(self):
        ids = self._selected_ids()
        if not ids:
            return
        self.controller.delete_markings(ids)
        self.changed_callback()

    def clear_markings(self):
        rec = self._recording()
        if rec is None:
            return
        answer = QtWidgets.QMessageBox.question(
            self, "Очистка разметки", "Удалить все отметки записи {}?".format(rec.id),
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No)
        if answer != QtWidgets.QMessageBox.Yes:
            return
        self.controller.clear_markings(rec.id)
        self.changed_callback()

    def auto_markings(self):
        rec = self._recording()
        rep_id = self.rep_combo.currentData()
        if rec is None or rep_id is None or self._audio is None:
            return
        intervals = energy_intervals(
            self._audio.data, self._audio.sample_rate,
            threshold=self.threshold_spin.value(),
            min_duration=self.min_dur_spin.value(),
            min_gap=self.min_gap_spin.value())
        if not intervals:
            self.hint.setText("Активность не найдена. Уменьшите порог.")
            return
        if self.replace_check.isChecked():
            count = self.controller.replace_markings(rec.id, rep_id, intervals)
        else:
            count = self.controller.add_markings_bulk(rec.id, rep_id, intervals)
        self.changed_callback()
        self.hint.setText("Найдено интервалов: {}. Проверьте и поправьте при необходимости.".format(count))

    def undo(self):
        if self.controller.undo():
            self.changed_callback()

    def redo(self):
        if self.controller.redo():
            self.changed_callback()

    def _select_step(self, step):
        if _editing_focus():
            return
        rows = self._markings()
        if not rows:
            return
        ids = self._selected_ids()
        index = 0
        if ids:
            for i, mark in enumerate(rows):
                if mark.id == ids[0]:
                    index = (i + step) % len(rows)
                    break
        self.table.selectRow(index)
        mark = rows[index]
        self.wave.select_region(mark.id)
        self.lane.set_selected(mark.id)
        self._playhead = mark.onset
        self.wave.set_playhead(mark.onset)
        self.lane.set_playhead(mark.onset)
        self._update_time_label()

    def _nudge(self, delta):
        if _editing_focus():
            return
        ids = self._selected_ids()
        if not ids:
            return
        mark = self.controller.project.find_marking(ids[0])
        if mark is None:
            return
        try:
            self.controller.update_marking(mark.id, onset=mark.onset + delta, offset=mark.offset + delta)
        except Exception as exc:
            self.hint.setText(str(exc))
        self.changed_callback()

    def shutdown(self):
        self.player.stop()


def Path_name(path):
    from pathlib import Path
    return Path(path).name

# -*- coding: utf-8 -*-
"""Записи и разметка: чистый верх, один ползунок, отложенная склейка, жесты."""

from pathlib import Path

from ..qt import QtWidgets, QtGui, Qt, QtCore, QShortcut
from ..audio.wavio import read_wav, WavReadError
from ..audio.segment import energy_intervals
from ..io import sidecar, originals
from . import theme
from .mapping import MappingDialog, NewClassDialog
from ..model.naming import slugify
from .ask import yes_no
from .waveform import WaveformView, class_color, HAVE_PYQTGRAPH
from . import icons
from .overview import Overview
from .lanes import LaneStack, LANE_H
from .volume import VolumeControl

WAV_SUFFIXES = {".wav", ".wave"}
UNRESOLVED = "__unresolved__"


def _exec_menu(menu):
    if hasattr(menu, "exec"):
        menu.exec(QtGui.QCursor.pos())
    else:
        menu.exec_(QtGui.QCursor.pos())


def _editing_focus():
    widget = QtWidgets.QApplication.focusWidget()
    return isinstance(widget, (QtWidgets.QLineEdit, QtWidgets.QPlainTextEdit,
                               QtWidgets.QTextEdit, QtWidgets.QAbstractSpinBox,
                               QtWidgets.QComboBox))


class PickClassDialog(QtWidgets.QDialog):
    """Выбор элемента класса (представителя) или создание нового класса.

    Используется из контекстного меню волны по выделению:
    «Выделить как элемент класса…» -> диалог -> создание маркинга.
    """

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self._result_id = ""
        self.setWindowTitle("Выделить как элемент класса")
        self.resize(480, 340)

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(QtWidgets.QLabel("Выберите класс (элемент):"))

        self.list = QtWidgets.QListWidget()
        self.list.itemDoubleClicked.connect(lambda *_: self._accept())
        layout.addWidget(self.list, 1)

        self._fill()

        bottom = QtWidgets.QHBoxLayout()
        self.btn_new = QtWidgets.QPushButton("Новый класс…")
        self.btn_new.clicked.connect(self._new_class)
        bottom.addWidget(self.btn_new)
        bottom.addStretch(1)
        layout.addLayout(bottom)

        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _fill(self):
        self.list.clear()
        project = self.controller.project
        if not project:
            return
        for rep in self._representatives():
            cls = project.find_class(rep.class_id) if rep.class_id else None
            text = "{} / {}".format(cls.name if cls else "(без класса)", rep.name)
            item = QtWidgets.QListWidgetItem(text)
            item.setData(Qt.UserRole, rep.id)
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)

    def _representatives(self):
        def order(rep):
            cls = self.controller.project.find_class(rep.class_id) if rep.class_id else None
            return (0 if cls is not None else 1,
                    (cls.name if cls else "").lower(),
                    rep.name.lower())
        return sorted(self.controller.project.representatives, key=order)

    def _accept(self):
        item = self.list.currentItem()
        if item is None:
            QtWidgets.QMessageBox.warning(self, "Ошибка", "Выберите класс")
            return
        self._result_id = item.data(Qt.UserRole)
        self.accept()

    def _new_class(self):
        dialog = NewClassDialog(self.controller, "", self)
        accepted = dialog.exec() if hasattr(dialog, "exec") else dialog.exec_()
        if accepted != QtWidgets.QDialog.Accepted:
            return
        name, _parent_id = dialog.values()
        existing = {c.id for c in self.controller.project.classes}
        class_id = slugify(name, existing, fallback="class")
        try:
            self.controller.add_class(class_id, name)
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка", str(exc))
            return
        try:
            rep = self.controller.resolve_label(name, name, class_id, "", remember=False)
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Ошибка", str(exc))
            return
        if rep is None:
            QtWidgets.QMessageBox.critical(
                self, "Ошибка",
                "Класс создан, но представитель не создан. "
                "Откройте вкладку «Классы» и добавьте представителя вручную.")
            return
        ident = getattr(rep, "id", rep)
        self._result_id = ident or ""
        self.accept()

    def result_id(self):
        return self._result_id


class MarkingTab(QtWidgets.QWidget):
    def __init__(self, controller, player, changed_callback, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.player = player
        self.changed_callback = changed_callback
        self._loading = False
        self._audio = None
        self._audio_key = None
        self._recording_id = None
        self._selected_mark = None
        self._playhead = 0.0
        self._scroll_guard = False
        self._clipboard = None
        self._was_playing = False
        self.setAcceptDrops(True)
        self._build_ui()
        self._build_shortcuts()
        self._apply_icons()
        theme.NOTIFIER.changed.connect(lambda *_: self._apply_icons())
        self.player.positionChanged.connect(self._on_position)
        self.player.playingChanged.connect(self._on_playing_changed)
        self.player.errorOccurred.connect(lambda text: self._say("Звук: " + text))
        self.refresh()

    # ---------- интерфейс ----------

    def _build_ui(self):
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(2, 6, 6, 6)
        root.setSpacing(4)

        splitter = QtWidgets.QSplitter(Qt.Vertical)
        splitter.setChildrenCollapsible(False)
        root.addWidget(splitter, 1)

        top = QtWidgets.QWidget()
        top_layout = QtWidgets.QHBoxLayout(top)
        top_layout.setContentsMargins(0, 0, 0, 0)

        files_panel = QtWidgets.QWidget()
        files_panel.setFixedWidth(240)
        self.files_panel = files_panel
        files_layout = QtWidgets.QVBoxLayout(files_panel)
        files_layout.setContentsMargins(0, 0, 10, 0)
        col_title = QtWidgets.QLabel("Наборы")
        col_title.setProperty("role", "title")
        files_layout.addWidget(col_title)
        self.collections_list = QtWidgets.QListWidget()
        self.collections_list.setMaximumHeight(118)
        self.collections_list.setContextMenuPolicy(Qt.CustomContextMenu)
        files_layout.addWidget(self.collections_list)
        col_buttons = QtWidgets.QHBoxLayout()
        self.btn_add_collection = QtWidgets.QPushButton("Добавить папку…")
        self.btn_relink_collection = QtWidgets.QPushButton("Перепривязать")
        col_buttons.addWidget(self.btn_add_collection)
        col_buttons.addWidget(self.btn_relink_collection)
        files_layout.addLayout(col_buttons)

        title = QtWidgets.QLabel("Записи")
        title.setProperty("role", "title")
        files_layout.addWidget(title)
        self.recordings_list = QtWidgets.QListWidget()
        self.recordings_list.setUniformItemSizes(True)
        self.recordings_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.recordings_list.setAcceptDrops(False)
        files_layout.addWidget(self.recordings_list, 1)
        self.btn_add_wav = QtWidgets.QPushButton("Добавить WAV…")
        self.copy_check = QtWidgets.QCheckBox("копировать в assets")
        files_layout.addWidget(self.btn_add_wav)
        files_layout.addWidget(self.copy_check)
        top_layout.addWidget(files_panel)

        wave_panel = QtWidgets.QWidget()
        wave_layout = QtWidgets.QVBoxLayout(wave_panel)
        wave_layout.setContentsMargins(4, 0, 0, 0)
        wave_layout.setSpacing(3)

        self.info_label = QtWidgets.QLabel("Нет записей")
        self.info_label.setProperty("role", "title")
        wave_layout.addWidget(self.info_label)

        transport = QtWidgets.QHBoxLayout()
        self.btn_rail = QtWidgets.QToolButton()
        self.btn_rail.setCheckable(True)
        self.btn_rail.setChecked(True)
        self.class_chip = QtWidgets.QToolButton()
        self.class_chip.setMinimumWidth(160)
        self.class_chip.setToolButtonStyle(Qt.ToolButtonTextOnly)
        transport.addWidget(self.btn_rail)
        transport.addWidget(self.class_chip)
        self.btn_play = QtWidgets.QPushButton()
        self.btn_play.setFixedWidth(38)
        self.btn_play.setToolTip("Воспроизвести / пауза (Space)")
        self.btn_stop = QtWidgets.QPushButton()
        self.btn_stop.setFixedWidth(38)
        self.btn_stop.setToolTip("Стоп и возврат курсора в начало")
        self.loop_check = QtWidgets.QCheckBox("цикл")
        self.time_label = QtWidgets.QLabel("0.000 / 0.000 с")
        self.time_label.setMinimumWidth(140)
        self.btn_undo = QtWidgets.QPushButton()
        self.btn_undo.setFixedWidth(34)
        self.btn_undo.setToolTip("Отменить (Ctrl+Z)")
        self.btn_redo = QtWidgets.QPushButton()
        self.btn_redo.setFixedWidth(34)
        self.btn_redo.setToolTip("Повторить (Ctrl+Y)")
        self.btn_fit = QtWidgets.QPushButton("Вписать")
        self.snap_check = QtWidgets.QCheckBox("привязка")
        self.snap_spin = QtWidgets.QDoubleSpinBox()
        self.snap_spin.setRange(0.001, 1.0)
        self.snap_spin.setDecimals(3)
        self.snap_spin.setValue(0.010)
        self.snap_spin.setSuffix(" с")
        for widget in (self.btn_play, self.btn_stop, self.loop_check, self.time_label,
                       self.btn_undo, self.btn_redo, self.btn_fit,
                       self.snap_check, self.snap_spin):
            transport.addWidget(widget)
        transport.addStretch(1)
        self.volume = VolumeControl(self.player)
        transport.addWidget(self.volume)
        self.backend_label = QtWidgets.QLabel("")
        self.backend_label.setProperty("role", "muted")
        transport.addWidget(self.backend_label)
        wave_layout.addLayout(transport)

        self.wave = WaveformView()
        wave_layout.addWidget(self.wave, 1)
        top_layout.addWidget(wave_panel, 1)
        splitter.addWidget(top)

        bottom = QtWidgets.QWidget()
        bottom_layout = QtWidgets.QVBoxLayout(bottom)
        bottom_layout.setContentsMargins(0, 6, 0, 0)
        bottom_layout.setSpacing(3)

        sources_bar = QtWidgets.QHBoxLayout()
        sources_title = QtWidgets.QLabel("Классы")
        sources_title.setProperty("role", "title")
        sources_bar.addWidget(sources_title)
        self.sources_count = QtWidgets.QLabel("0")
        self.sources_count.setProperty("role", "muted")
        sources_bar.addWidget(self.sources_count)
        self.search_edit = QtWidgets.QLineEdit()
        self.search_edit.setPlaceholderText("Поиск класса…")
        self.search_edit.setMaximumWidth(230)
        sources_bar.addWidget(self.search_edit)
        self.only_marked = QtWidgets.QCheckBox("только с разметкой")
        sources_bar.addWidget(self.only_marked)
        self.btn_pending = QtWidgets.QPushButton("Неразобранные метки")
        self.btn_pending.setVisible(False)
        sources_bar.addWidget(self.btn_pending)
        self.btn_collapse = QtWidgets.QToolButton()
        self.btn_collapse.setText("Свернуть все")
        self.btn_collapse.setToolButtonStyle(Qt.ToolButtonTextOnly)
        sources_bar.addWidget(self.btn_collapse)
        sources_bar.addStretch(1)
        bottom_layout.addLayout(sources_bar)

        self.lanes = LaneStack()
        self.lane_area = QtWidgets.QScrollArea()
        self.lane_area.setWidgetResizable(True)
        self.lane_area.setWidget(self.lanes)
        self.lane_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.lane_area.setMinimumHeight(132)
        bottom_layout.addWidget(self.lane_area, 1)

        self.edit_row = QtWidgets.QWidget()
        edit_layout = QtWidgets.QHBoxLayout(self.edit_row)
        edit_layout.setContentsMargins(0, 0, 0, 0)
        self.sel_label = QtWidgets.QLabel("")
        self.sel_label.setMinimumWidth(190)
        edit_layout.addWidget(self.sel_label)
        edit_layout.addWidget(QtWidgets.QLabel("начало"))
        self.spin_onset = QtWidgets.QDoubleSpinBox()
        self.spin_onset.setRange(0.0, 36000.0)
        self.spin_onset.setDecimals(3)
        self.spin_onset.setSingleStep(0.01)
        self.spin_onset.setKeyboardTracking(False)
        edit_layout.addWidget(self.spin_onset)
        edit_layout.addWidget(QtWidgets.QLabel("конец"))
        self.spin_offset = QtWidgets.QDoubleSpinBox()
        self.spin_offset.setRange(0.0, 36000.0)
        self.spin_offset.setDecimals(3)
        self.spin_offset.setSingleStep(0.01)
        self.spin_offset.setKeyboardTracking(False)
        edit_layout.addWidget(self.spin_offset)
        self.duration_label = QtWidgets.QLabel("")
        self.duration_label.setProperty("role", "muted")
        edit_layout.addWidget(self.duration_label)
        edit_layout.addStretch(1)
        bottom_layout.addWidget(self.edit_row)

        splitter.addWidget(bottom)
        splitter.setSizes([560, 300])

        self.overview = Overview()
        root.addWidget(self.overview)

        self.status = QtWidgets.QLabel("")
        self.status.setProperty("role", "muted")
        root.addWidget(self.status)

        self.recordings_list.currentItemChanged.connect(self._on_recording_selected)
        self.recordings_list.customContextMenuRequested.connect(self._recordings_menu)
        self.collections_list.currentItemChanged.connect(self._on_collection_changed)
        self.collections_list.customContextMenuRequested.connect(self._collections_menu)
        self.btn_add_collection.clicked.connect(self.add_collection_folder)
        self.btn_relink_collection.clicked.connect(self.relink_collection)
        self.btn_pending.clicked.connect(self.open_mapping)
        self.btn_collapse.clicked.connect(self._toggle_all_groups)
        self.btn_add_wav.clicked.connect(self.add_wav)
        self.btn_play.clicked.connect(self.play_selection)
        self.btn_stop.clicked.connect(self.stop_playback)
        self.btn_undo.clicked.connect(self.undo)
        self.btn_redo.clicked.connect(self.redo)
        self.btn_fit.clicked.connect(lambda: self.wave.fit())
        self.snap_check.toggled.connect(self._apply_snap)
        self.snap_spin.valueChanged.connect(self._apply_snap)
        self.spin_onset.valueChanged.connect(lambda v: self._edit_time("onset", v))
        self.spin_offset.valueChanged.connect(lambda v: self._edit_time("offset", v))
        self.search_edit.textChanged.connect(lambda *_: self._reload_lanes())
        self.only_marked.toggled.connect(lambda *_: self._reload_lanes())
        self.overview.viewMoved.connect(self._on_overview_move)
        self.overview.seekRequested.connect(self._on_seek)
        self.btn_rail.toggled.connect(self.set_left_visible)
        self.class_chip.clicked.connect(self._class_menu)
        self.wave.markingCopied.connect(self._on_wave_copied)
        self.lanes.selectionRequested.connect(self.wave.set_selection)
        self.lanes.seekRequested.connect(self._on_seek)

        self.wave.selectionChanged.connect(self.lanes.set_selection)
        self.wave.seekRequested.connect(self._on_seek)
        self.wave.viewChanged.connect(self._on_view_changed)
        self.wave.createRequested.connect(self._create_fragment)
        self.wave.assignRequested.connect(self._assign_first_source)
        self.wave.markingActivated.connect(self._on_mark_activated)
        self.wave.playRequested.connect(self._play_range)
        self.wave.markingSelected.connect(self._on_mark_selected)
        self.wave.markingEdited.connect(self._on_wave_edited)
        self.wave.focusCleared.connect(self._on_focus_cleared)
        self.wave.contextRequested.connect(self._wave_menu)
        self.wave.scrubStarted.connect(self._on_scrub_start)
        self.wave.scrubMoved.connect(self._on_scrub_move)
        self.wave.scrubFinished.connect(self._on_scrub_end)

        self.lanes.markingCreated.connect(self._on_mark_created)
        self.lanes.markingChanged.connect(self._on_mark_changed)
        self.lanes.markingCopied.connect(self._on_mark_copied)
        self.lanes.markingSelected.connect(self._on_mark_selected)
        self.lanes.markingActivated.connect(self._on_mark_activated)
        self.lanes.laneClicked.connect(self._on_lane_clicked)
        self.lanes.activeChanged.connect(self._on_active_changed)
        self.lanes.panDelta.connect(self.wave.shift_view)
        self.lanes.zoomRequested.connect(lambda factor: self.wave.zoom(factor))
        self.lanes.contextRequested.connect(self._lane_menu)
        self.lanes.groupToggled.connect(lambda *_: self._update_collapse_button())

    def _build_shortcuts(self):
        """Ctrl+Z / Ctrl+Y / Ctrl+O принадлежат главному окну — здесь их нет."""
        def bind(sequence, handler):
            shortcut = QShortcut(QtGui.QKeySequence(sequence), self)
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(handler)

        bind("Space", lambda: None if _editing_focus() else self.play_selection())
        bind("P", lambda: None if _editing_focus() else self.play_marking())
        bind("Delete", lambda: None if _editing_focus() else self.delete_marking())
        bind("Return", lambda: None if _editing_focus() else self.create_from_selection())
        bind("Enter", lambda: None if _editing_focus() else self.create_from_selection())
        bind("Ctrl+A", lambda: None if _editing_focus() else self.wave.select_all())
        bind("Ctrl+D", lambda: None if _editing_focus() else self.duplicate_marking())
        bind("Ctrl+C", lambda: None if _editing_focus() else self.copy_marking())
        bind("Ctrl+V", lambda: None if _editing_focus() else self.paste_marking())
        bind("Ctrl+I", self.add_wav)
        bind("Ctrl+Shift+I", self.add_collection_folder)
        bind("F", lambda: self.wave.fit())
        bind("+", lambda: self.wave.zoom(0.6))
        bind("=", lambda: self.wave.zoom(0.6))
        bind("-", lambda: self.wave.zoom(1.6))
        bind("Esc", self._escape)
        bind("Shift+Right", lambda: self._nudge(0.01))
        bind("Shift+Left", lambda: self._nudge(-0.01))
        bind("Alt+Right", lambda: self._pan(0.25))
        bind("Alt+Left", lambda: self._pan(-0.25))
        bind("Alt+Down", lambda: self._step_source(1))
        bind("Alt+Up", lambda: self._step_source(-1))
        bind("Ctrl+Down", lambda: self._step_mark(1))
        bind("Ctrl+Up", lambda: self._step_mark(-1))
        bind("[", lambda: self._set_boundary("onset"))
        bind("]", lambda: self._set_boundary("offset"))
        bind("L", lambda: self.loop_check.toggle())
        bind("Home", lambda: self._on_seek(0.0))
        for number in range(1, 10):
            bind(str(number), lambda n=number: self._set_class_by_index(n - 1))

    # ---------- служебное ----------

    def _apply_icons(self):
        self.btn_play.setIcon(icons.icon("pause" if self.player.playing else "play"))
        self.btn_stop.setIcon(icons.icon("stop"))
        self.btn_undo.setIcon(icons.icon("undo"))
        self.btn_redo.setIcon(icons.icon("redo"))
        self.btn_fit.setIcon(icons.icon("fit"))
        self.btn_add_wav.setIcon(icons.icon("plus"))
        self.btn_add_collection.setIcon(icons.icon("folder"))
        self.btn_collapse.setIcon(icons.icon("chevron_down"))
        self.btn_collapse.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        for widget in (self.btn_play, self.btn_stop, self.btn_undo, self.btn_redo,
                       self.btn_fit, self.btn_add_wav, self.btn_add_collection,
                       self.btn_collapse):
            widget.setIconSize(QtCore.QSize(16, 16))

    def _reset_playhead(self):
        """Курсор в начало выделения, иначе в начало записи."""
        start, end = self.wave.selection()
        base = start if end - start >= 0.01 else 0.0
        duration = self._audio.duration if self._audio is not None else 0.0
        self._playhead = max(0.0, min(base, duration))
        self.wave.set_playhead(self._playhead)
        self.lanes.set_playhead(self._playhead)
        self.overview.set_playhead(self._playhead)
        self._update_time_label()

    def stop_playback(self):
        self.player.stop()
        self._reset_playhead()
        self._update_controls()

    def _on_playing_changed(self, playing):
        self._update_controls()
        self._apply_icons()
        if not playing and self._audio is not None:
            if self._playhead >= self._audio.duration - 0.02:
                self._reset_playhead()

    def _play_range(self, onset, offset):
        rec = self._recording()
        if rec is None or self._audio is None or offset - onset < 0.01:
            return
        self._playhead = max(0.0, float(onset))
        self.wave.set_playhead(self._playhead)
        self.lanes.set_playhead(self._playhead)
        self.overview.set_playhead(self._playhead)
        self._update_time_label()
        self.player.play(self.controller.resolve_recording_path(rec),
                         start=float(onset), end=float(offset),
                         loop=self.loop_check.isChecked())

    def _select_mark(self, mark_id):
        mark = self.controller.project.find_marking(mark_id) if mark_id else None
        if mark is None:
            return
        self.wave.set_selection(mark.onset, mark.offset)
        self._focus_on(mark_id)

    def _update_class_chip(self):
        lane = self.lanes.active_lane()
        name, color = "класс не выбран", theme.C["muted"]
        if lane and self.controller.is_open:
            rep = self.controller.project.find_representative(lane)
            if rep is not None:
                name, color = rep.name, class_color(rep.class_id)
            elif lane == UNRESOLVED:
                name = "Не разобрано"
        ids = self.lanes.lane_ids()
        number = ids.index(lane) + 1 if lane in ids and ids.index(lane) < 9 else 0
        self.class_chip.setText("{}  {}".format(number, name) if number else name)
        self.class_chip.setStyleSheet(
            "QToolButton {{ background: {}; color: {}; border: 1px solid {}; "
            "border-radius: 6px; padding: 4px 10px; font-weight: 600; }}".format(
                color, theme.on_color(color), theme.C["border_strong"]))

    def _class_menu(self):
        ids = self.lanes.lane_ids()
        if not ids:
            return
        menu = QtWidgets.QMenu(self)
        for index, lane in enumerate(ids):
            rep = self.controller.project.find_representative(lane)
            name = rep.name if rep else ("Не разобрано" if lane == UNRESOLVED else lane)
            action = menu.addAction("{}  {}".format(index + 1, name) if index < 9 else name)
            action.setCheckable(True)
            action.setChecked(lane == self.lanes.active_lane())
            action.triggered.connect(
                lambda checked=False, ident=lane: self.lanes.set_active(ident))
        _exec_menu(menu)

    def _set_class_by_index(self, index):
        if _editing_focus():
            return
        ids = self.lanes.lane_ids()
        if 0 <= index < len(ids):
            self.lanes.set_active(ids[index])

    def _step_mark(self, step):
        if _editing_focus():
            return
        marks = self._marks()
        if not marks:
            return
        ids = [m.id for m in marks]
        if self._selected_mark in ids:
            index = (ids.index(self._selected_mark) + step) % len(ids)
        else:
            index = 0 if step > 0 else len(ids) - 1
        mark = marks[index]
        self._focus_on(mark.id)
        start, end = self.wave.current_view()
        span = end - start
        if mark.onset < start or mark.offset > end:
            new_start = max(0.0, mark.onset - span * 0.15)
            self.wave.set_view(new_start, new_start + span)
        row = self.lanes.lane_index(mark.representative_id)
        if row >= 0:
            self.lane_area.ensureVisible(0, row * LANE_H, 0, LANE_H + 4)

    def _set_boundary(self, which):
        if _editing_focus() or not self._selected_mark:
            return
        mark = self.controller.project.find_marking(self._selected_mark)
        if mark is None:
            return
        try:
            if which == "onset":
                self.controller.update_marking(mark.id, merge=False,
                                               onset=min(self._playhead, mark.offset - 0.01))
            else:
                self.controller.update_marking(mark.id, merge=False,
                                               offset=max(self._playhead, mark.onset + 0.01))
        except Exception as exc:
            self._say(str(exc))
            return
        self._settle(mark.id)
        self._after_change()

    def set_left_visible(self, visible):
        self.files_panel.setVisible(bool(visible))
        self.btn_rail.setChecked(bool(visible))

    def left_visible(self):
        return self.btn_rail.isChecked()

    def _on_overview_move(self, start):
        a, b = self.wave.current_view()
        self.wave.set_view(start, start + (b - a))

    def _on_wave_copied(self, mark_id, onset, offset):
        rec = self._recording()
        source = self.controller.project.find_marking(mark_id) if mark_id else None
        if rec is None or source is None:
            return
        try:
            mark = self.controller.add_marking(rec.id, source.representative_id,
                                               onset, offset, merge=False,
                                               confidence=source.confidence,
                                               source=source.source, note=source.note)
        except Exception as exc:
            self._say(str(exc))
            return
        self._focus_on(mark.id)
        self._repair_selection_after_create(mark.id, source.representative_id, onset, offset)
        self._after_change("Копия создана")

    def _say(self, text):
        self.status.setText(text)
        window = self.window()
        if window is not None and hasattr(window, "statusBar"):
            window.statusBar().showMessage(text, 5000)

    def _trigger_window(self, action_name):
        window = self.window()
        action = getattr(window, action_name, None)
        if action is not None and hasattr(action, "trigger"):
            action.trigger()
            return True
        return False

    def _recording(self):
        if not self.controller.is_open or not self._recording_id:
            return None
        return self.controller.project.find_recording(self._recording_id)

    def _marks(self):
        rec = self._recording()
        return [] if rec is None else self.controller.project.markings_of(rec.id)

    def _representatives(self):
        if not self.controller.is_open:
            return []
        project = self.controller.project

        def order(rep):
            cls = project.find_class(rep.class_id) if rep.class_id else None
            return (0 if cls is not None else 1,
                    (cls.name if cls else "").lower(),
                    rep.name.lower())

        return sorted(project.representatives, key=order)

    def _first_source(self):
        reps = self._representatives()
        return reps[0].id if reps else None

    def _settle(self, mark_id=None):
        rec = self._recording()
        if rec is None:
            return
        rep_id = None
        if mark_id:
            mark = self.controller.project.find_marking(mark_id)
            rep_id = mark.representative_id if mark else None
        removed = self.controller.settle_markings(rec.id, rep_id)
        if removed:
            self.changed_callback()
            self._say("Склеено фрагментов: {}".format(removed))

    def _focus_on(self, mark_id):
        previous = self._selected_mark
        if previous and previous != mark_id:
            self._settle(previous)
        if mark_id and (not self.controller.is_open or
                        self.controller.project.find_marking(mark_id) is None):
            mark_id = None
        self._selected_mark = mark_id
        self.wave.set_focus(mark_id)
        self.lanes.set_selected(mark_id)
        self._reload_selection_row()
        self._update_controls()

    def refresh(self):
        self._loading = True
        try:
            self._reload_collections()
            self._reload_recordings()
            if self._selected_mark:
                rec = self._recording()
                mark = self.controller.project.find_marking(self._selected_mark) \
                    if self.controller.is_open else None
                if mark is None or rec is None or mark.recording_id != rec.id:
                    self._selected_mark = None
            self._load_audio()
            self._reload_lanes()
            self._reload_selection_row()
            self._update_controls()
            self._update_pending()
        finally:
            self._loading = False

    def _on_collection_changed(self, *_):
        if self._loading or not self.controller.is_open:
            return
        self._settle(self._selected_mark)
        self.player.stop()
        self._selected_mark = None
        self._audio_key = None
        self._reload_recordings()
        self._load_audio()
        self._reload_lanes()
        self._reload_selection_row()
        self._update_controls()

    def _active_collection(self):
        item = self.collections_list.currentItem() if hasattr(self, "collections_list") else None
        return item.data(Qt.UserRole) if item is not None else ""

    def _reload_collections(self):
        current = self._active_collection()
        self.collections_list.blockSignals(True)
        self.collections_list.clear()
        all_item = QtWidgets.QListWidgetItem("Все наборы")
        all_item.setData(Qt.UserRole, "")
        self.collections_list.addItem(all_item)
        if self.controller.is_open:
            for collection in self.controller.project.collections:
                root = self.controller.collection_root(collection)
                count = len(self.controller.recordings_of_collection(collection.id))
                item = QtWidgets.QListWidgetItem("{}   ·   {}".format(collection.name, count))
                item.setToolTip(str(root))
                item.setData(Qt.UserRole, collection.id)
                if not root.is_dir():
                    item.setForeground(QtGui.QBrush(QtGui.QColor(theme.C["danger"])))
                    item.setToolTip(str(root) + "\nПапка недоступна — перепривяжите набор")
                self.collections_list.addItem(item)
                if collection.id == current:
                    self.collections_list.setCurrentItem(item)
        if self.collections_list.currentItem() is None:
            self.collections_list.setCurrentRow(0)
        self.collections_list.blockSignals(False)
        self.btn_relink_collection.setEnabled(bool(self._active_collection()))

    def _reload_recordings(self):
        previous = self._recording_id
        current = self._recording_id
        collection_id = self._active_collection()
        self.recordings_list.blockSignals(True)
        self.recordings_list.clear()
        if self.controller.is_open:
            project = self.controller.project
            counts = {}
            for mark in project.markings:
                counts[mark.recording_id] = counts.get(mark.recording_id, 0) + 1
            for rec in self.controller.recordings_of_collection(collection_id):
                name = Path(rec.file).name
                if not collection_id:
                    collection = project.find_collection(rec.collection_id)
                    if collection is not None:
                        name = "{} / {}".format(collection.name, name)
                marker = "   · исх" if self.controller.has_original(rec.id) else ""
                item = QtWidgets.QListWidgetItem("{}   ·   {}{}".format(
                    name, counts.get(rec.id, 0), marker))
                item.setToolTip("{}\n{:.2f} с, {} Гц".format(
                    self.controller.resolve_recording_path(rec), rec.duration_s, rec.sample_rate))
                item.setData(Qt.UserRole, rec.id)
                self.recordings_list.addItem(item)
                if rec.id == current:
                    self.recordings_list.setCurrentItem(item)
        if self.recordings_list.currentItem() is None and self.recordings_list.count():
            self.recordings_list.setCurrentRow(0)
        item = self.recordings_list.currentItem()
        self._recording_id = item.data(Qt.UserRole) if item is not None else None
        if self._recording_id != previous:
            self._audio_key = None
            if self._selected_mark:
                mark = self.controller.project.find_marking(self._selected_mark) \
                    if self.controller.is_open else None
                if mark is None or mark.recording_id != self._recording_id:
                    self._selected_mark = None
        self.recordings_list.blockSignals(False)

    def _load_audio(self):
        rec = self._recording()
        if rec is None:
            self._audio = None
            self._audio_key = None
            self.wave.clear_audio()
            self.info_label.setText("Нет записей")
            return
        key = self.controller.recording_signature(rec)
        if key == self._audio_key:
            return
        self._audio_key = key
        self._audio = None
        try:
            self._audio = read_wav(self.controller.resolve_recording_path(rec))
        except (WavReadError, ValueError, OSError) as exc:
            self.info_label.setText(str(exc))
            self.wave.clear_audio()
            return
        if self._audio.duration > 0 and abs(float(rec.duration_s or 0) - self._audio.duration) > 0.02:
            rec.duration_s = round(self._audio.duration, 6)
            rec.sample_rate = self._audio.sample_rate
        self.wave.set_audio(self._audio.data, self._audio.sample_rate, self._audio.duration)
        self.lanes.set_duration(self._audio.duration)
        self.lanes.set_view(0.0, max(self._audio.duration, 0.1))
        self.overview.set_duration(self._audio.duration)
        self.overview.set_view(0.0, max(self._audio.duration, 0.1))
        self._playhead = 0.0
        self.wave.set_playhead(0.0)
        self.lanes.set_playhead(0.0)
        self.overview.set_playhead(0.0)
        self._update_time_label()
        self.info_label.setText("{}   ·   {:.3f} с   ·   {} Гц".format(
            Path(rec.file).name, self._audio.duration, self._audio.sample_rate))

    def _sync_wave_marks(self):
        active = self.lanes.active_lane()
        project = self.controller.project
        marks, overview = [], []
        for mark in self._marks():
            rep = project.find_representative(mark.representative_id) \
                if mark.representative_id else None
            if rep is None:
                color, label, lane = theme.C["muted"], mark.label or "метка", UNRESOLVED
                is_active = active == UNRESOLVED
            else:
                color, label, lane = class_color(rep.class_id), rep.name, rep.id
                is_active = mark.representative_id == active
            marks.append({"id": mark.id, "onset": mark.onset, "offset": mark.offset,
                          "color": color, "label": label, "lane": lane,
                          "active": is_active})
            overview.append((mark.onset, mark.offset, color))
        self.wave.set_markings(marks)
        self.wave.set_focus(self._selected_mark)
        self.overview.set_marks(overview)

    def _reload_lanes(self):
        project = self.controller.project if self.controller.is_open else None
        lanes, marks, total = [], {}, 0
        if project is not None:
            query = self.search_edit.text().strip().lower()
            marked_only = self.only_marked.isChecked()
            current = self._marks()
            counts = {}
            for mark in current:
                counts[mark.representative_id] = counts.get(mark.representative_id, 0) + 1
            for rep in self._representatives():
                total += 1
                if query and query not in rep.name.lower():
                    continue
                if marked_only and not counts.get(rep.id):
                    continue
                cls = project.find_class(rep.class_id)
                lanes.append({"id": rep.id,
                              "name": rep.name,
                              "color": class_color(rep.class_id),
                              "group": rep.class_id or "__none__",
                              "group_name": cls.name if cls is not None else "Без группы"})
                marks[rep.id] = [{"id": m.id, "onset": m.onset, "offset": m.offset,
                                  "label": rep.name}
                                 for m in current if m.representative_id == rep.id]
        unresolved = [m for m in self._marks() if not m.representative_id]
        if unresolved:
            lanes.insert(0, {"id": UNRESOLVED, "name": "Не разобрано",
                             "color": theme.C["muted"],
                             "group": "__unresolved__",
                             "group_name": "Неразобранные метки"})
            marks[UNRESOLVED] = [{"id": m.id, "onset": m.onset, "offset": m.offset,
                                  "label": m.label or "метка"} for m in unresolved]
        self.lanes.set_lanes(lanes)
        self.lanes.set_markings(marks)
        self.lanes.set_selected(self._selected_mark)
        self.sources_count.setText("{} из {}".format(len(lanes), total))
        self._sync_wave_marks()
        self._update_collapse_button()
        self._update_class_chip()

    def _toggle_all_groups(self):
        if self.lanes.all_collapsed():
            self.lanes.expand_all()
        else:
            self.lanes.collapse_all()
        self._update_collapse_button()

    def _update_collapse_button(self):
        self.btn_collapse.setText("Развернуть все" if self.lanes.all_collapsed()
                                  else "Свернуть все")

    def _reload_selection_row(self):
        mark = self.controller.project.find_marking(self._selected_mark) \
            if self.controller.is_open and self._selected_mark else None
        self.spin_onset.blockSignals(True)
        self.spin_offset.blockSignals(True)
        if mark is None:
            self.edit_row.setVisible(False)
            self.spin_onset.setValue(0.0)
            self.spin_offset.setValue(0.0)
        else:
            rep = self.controller.project.find_representative(mark.representative_id)
            self.sel_label.setText(rep.name if rep else mark.representative_id)
            self.spin_onset.setValue(mark.onset)
            self.spin_offset.setValue(mark.offset)
            self.duration_label.setText("{:.3f} с".format(mark.length))
            self.edit_row.setVisible(True)
        self.spin_onset.blockSignals(False)
        self.spin_offset.blockSignals(False)

    def _update_controls(self):
        opened = self.controller.is_open
        rec = self._recording() is not None
        audio = self._audio is not None
        sound = self.player.available
        self.btn_add_wav.setEnabled(opened)
        self.btn_add_collection.setEnabled(opened)
        self.btn_relink_collection.setEnabled(opened and bool(self._active_collection()))
        self.copy_check.setEnabled(opened)
        self.recordings_list.setEnabled(opened)
        self.btn_play.setEnabled(audio and sound)
        self.btn_play.setIcon(icons.icon("pause" if self.player.playing else "play"))
        self.btn_stop.setEnabled(sound)
        self.btn_undo.setEnabled(self.controller.can_undo)
        self.btn_redo.setEnabled(self.controller.can_redo)
        for widget in (self.btn_fit, self.snap_check, self.snap_spin):
            widget.setEnabled(audio and HAVE_PYQTGRAPH)
        self.overview.setEnabled(audio)
        if not sound:
            self.backend_label.setText("звук недоступен")
            self.backend_label.setToolTip(self.player.error_text or "нет аудио-бэкенда")
        else:
            self.backend_label.setText("звук: " + self.player.backend_name)
            self.backend_label.setToolTip("")

    def _update_time_label(self):
        duration = self._audio.duration if self._audio else 0.0
        self.time_label.setText("{:.3f} / {:.3f} с".format(
            min(self._playhead, duration), duration))

    # ---------- импорт ----------

    def _import_paths(self, paths, collection_id=None):
        if not self.controller.is_open:
            return
        copy = self.copy_check.isChecked()
        folders, files = [], []
        for raw in paths:
            path = Path(raw)
            if path.is_dir():
                folders.append(path)
                files.extend(sorted(p for p in path.rglob("*")
                                    if p.is_file() and p.suffix.lower() in WAV_SUFFIXES))
            elif path.is_file() and path.suffix.lower() in WAV_SUFFIXES:
                files.append(path)
        if not files:
            self._say("WAV не найдены")
            return
        if folders and not copy and collection_id is None:
            collection_id = self.controller.collection_for_folder(folders[0]).id
        added, skipped, imported, errors = 0, 0, 0, []
        last = None
        progress = QtWidgets.QProgressDialog(
            "Загрузка записей и CSV-разметки…", "", 0, max(1, len(files)), self)
        progress.setWindowTitle("acustic")
        progress.setWindowModality(Qt.WindowModal)
        progress.setCancelButton(None)
        progress.setMinimumDuration(0)
        progress.setMinimumWidth(440)
        progress.show()
        try:
            for index, path in enumerate(files, start=1):
                progress.setLabelText("{}  ({}/{})".format(path.name, index, len(files)))
                progress.setValue(index - 1)
                QtWidgets.QApplication.processEvents()
                try:
                    rec = self.controller.add_recording_from_file(
                        path, copy=copy, collection_id=collection_id)
                    if rec is None:
                        skipped += 1
                        continue
                    last = rec
                    added += 1
                    imported += sidecar.import_sidecar(self.controller, rec)
                except Exception as exc:
                    errors.append("{}: {}".format(path.name, exc))
            progress.setValue(len(files))
        finally:
            progress.close()
        if last is not None:
            self._recording_id = last.id
            self._audio_key = None
        self.changed_callback()
        text = "Добавлено записей: {}".format(added)
        if skipped:
            text += ", уже было: {}".format(skipped)
        if imported:
            text += ", меток из CSV: {}".format(imported)
        if errors:
            text += ", ошибок: {}".format(len(errors))
        self._say(text)
        if self.controller.pending_labels():
            self.open_mapping()

    def add_wav(self):
        paths, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self, "Выберите WAV", "", "WAV (*.wav *.wave);;Все файлы (*)")
        if paths:
            self._import_paths(paths)

    def add_folder(self):
        folder = QtWidgets.QFileDialog.getExistingDirectory(self, "Папка с WAV")
        if folder:
            self._import_paths([folder])

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if paths:
            self._import_paths(paths)
            event.acceptProposedAction()

    # ---------- меню ----------

    def _fragment_menu(self, mark_id):
        menu = QtWidgets.QMenu(self)
        menu.addAction("Дублировать", lambda: self.duplicate_marking(mark_id))
        menu.addAction("Удалить", lambda: self.delete_marking(mark_id))
        _exec_menu(menu)

    def _wave_menu(self, time, mark_id):
        if self._recording() is None:
            return
        from .hittest import menu_actions
        start, end = self.wave.selection()
        has_sel = end - start >= 0.01
        keys = menu_actions(has_sel, mark_id, bool(self._clipboard), self._audio is not None)
        menu = QtWidgets.QMenu(self)
        duration = self._audio.duration if self._audio else time
        for key in keys:
            if key == "separator":
                menu.addSeparator()
            elif key == "play_mark":
                menu.addAction("Проиграть фрагмент",
                               lambda ident=mark_id: self._on_mark_activated(ident))
            elif key == "select_mark":
                menu.addAction("Выделить фрагмент",
                               lambda ident=mark_id: self._select_mark(ident))
            elif key == "duplicate":
                menu.addAction("Дублировать",
                               lambda ident=mark_id: self.duplicate_marking(ident))
            elif key == "delete":
                menu.addAction("Удалить",
                               lambda ident=mark_id: self.delete_marking(ident))
            elif key == "create_selection":
                menu.addAction("Выделить как элемент класса…",
                               lambda a=start, b=end: self._create_with_class_dialog(a, b))
            elif key == "play_selection":
                menu.addAction("Проиграть выделение",
                               lambda a=start, b=end: self._play_range(a, b))
            elif key == "create_here":
                menu.addAction("Создать фрагмент здесь", lambda t=time: self._create_at(t))
            elif key == "play_here":
                menu.addAction("Проиграть отсюда",
                               lambda t=time, d=duration: self._play_range(t, d))
            elif key == "paste":
                menu.addAction("Вставить", self.paste_marking)
            elif key == "select_all":
                menu.addAction("Выделить всё", self.wave.select_all)
            elif key == "clear_selection":
                menu.addAction("Снять выделение", self.wave.clear_selection)
        _exec_menu(menu)

    def _lane_menu(self, lane_id, mark_id, time):
        if self._recording() is None or not lane_id:
            return
        if mark_id:
            self._fragment_menu(mark_id)
            return
        menu = QtWidgets.QMenu(self)
        unresolved = lane_id == UNRESOLVED
        start, end = self.wave.selection()
        if end - start >= 0.01:
            action = menu.addAction("Создать фрагмент",
                                    lambda: self._create_for(lane_id, None, (start, end)))
        else:
            action = menu.addAction("Создать фрагмент", lambda: self._create_for(lane_id, time))
        action.setEnabled(not unresolved)
        if self._clipboard:
            paste = menu.addAction("Вставить", lambda: self._paste_into(lane_id))
            paste.setEnabled(not unresolved)
        auto = menu.addAction("Автозаполнение", lambda: self.auto_fill_dialog(lane_id))
        auto.setEnabled(not unresolved)
        _exec_menu(menu)

    def _recordings_menu(self, point):
        item = self.recordings_list.itemAt(point)
        menu = QtWidgets.QMenu(self)
        menu.addAction("Добавить WAV…", self.add_wav)
        if item is not None:
            rec_id = item.data(Qt.UserRole)
            menu.addSeparator()
            action = menu.addAction("Вернуть исходную разметку",
                                    lambda: self.revert_original(rec_id))
            action.setEnabled(self.controller.has_original(rec_id))
            menu.addAction("Перечитать разметку с диска", lambda: self.reread_csv(rec_id))
            menu.addSeparator()
            menu.addAction("Удалить запись", lambda: self.delete_recording(rec_id))
        if self.controller.is_open and self.controller.pending_labels():
            menu.addSeparator()
            menu.addAction("Назначить классы новым меткам…", self.open_mapping)
        _exec_menu(menu)

    # ---------- навигация ----------

    def _pan(self, fraction):
        start, end = self.wave.current_view()
        self.wave.shift_view((end - start) * fraction)

    def _step_source(self, step):
        ids = self.lanes.lane_ids()
        if not ids:
            return
        active = self.lanes.active_lane()
        if active in ids:
            index = (ids.index(active) + step) % len(ids)
        else:
            index = 0 if step >= 0 else len(ids) - 1
        self.lanes.set_active(ids[index])

    def _on_active_changed(self, lane_id):
        self._update_class_chip()
        index = self.lanes.lane_index(lane_id)
        if index >= 0:
            self.lane_area.ensureVisible(0, index * LANE_H, 0, LANE_H + 4)
        self._sync_wave_marks()

    def _escape(self):
        focus = QtWidgets.QApplication.focusWidget()
        if focus is self.search_edit:
            self.search_edit.clear()
            focus.clearFocus()
            return
        self._settle(self._selected_mark)
        self._selected_mark = None
        self.wave.set_focus(None)
        self.wave.clear_selection()
        self._reload_lanes()
        self._reload_selection_row()

    # ---------- скраб ----------

    def _on_scrub_start(self):
        self._was_playing = self.player.playing
        if self._was_playing:
            self.player.stop()

    def _on_scrub_move(self, time):
        self._playhead = time
        self.lanes.set_playhead(time)
        self._update_time_label()

    def _on_scrub_end(self, time):
        self._playhead = time
        self.lanes.set_playhead(time)
        self._update_time_label()
        rec = self._recording()
        if self._was_playing and rec is not None and self._audio is not None:
            self.player.play(self.controller.resolve_recording_path(rec), start=time,
                             end=self._audio.duration, loop=self.loop_check.isChecked())
        self._was_playing = False

    # ---------- события ----------

    def _on_recording_selected(self, current, _previous=None):
        if self._loading or current is None:
            return
        new_id = current.data(Qt.UserRole)
        self._settle(self._selected_mark)
        self.player.stop()
        self._recording_id = new_id
        self._audio_key = None
        self._selected_mark = None
        self.refresh()

    def _apply_snap(self, *_):
        step = self.snap_spin.value() if self.snap_check.isChecked() else None
        self.wave.set_snap(step)
        self.lanes.set_snap(step)

    def _on_seek(self, time):
        rec = self._recording()
        if rec is None or self._audio is None:
            return
        duration = self._audio.duration
        time = max(0.0, min(float(time), duration))
        self._playhead = time
        self.wave.set_playhead(time)
        self.lanes.set_playhead(time)
        self.overview.set_playhead(time)
        self._update_time_label()
        if self.player.playing:
            self.player.stop()
            end = duration
            start_sel, end_sel = self.wave.selection()
            if end_sel - start_sel >= 0.01 and start_sel <= time < end_sel:
                end = end_sel
            if end - time < 0.01:
                time = 0.0
                self._playhead = 0.0
                self.wave.set_playhead(0.0)
                self.lanes.set_playhead(0.0)
                self.overview.set_playhead(0.0)
                end = duration
            self.player.play(self.controller.resolve_recording_path(rec),
                             start=time, end=end, loop=self.loop_check.isChecked())

    def _on_view_changed(self, start, end):
        self.lanes.set_view(start, end)
        self.overview.set_view(start, end)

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
        duration = self._audio.duration if self._audio else position
        self._playhead = max(0.0, min(position, duration))
        self.wave.set_playhead(self._playhead)
        self.lanes.set_playhead(self._playhead)
        self.overview.set_playhead(self._playhead)
        self._update_time_label()

    def _after_change(self, note=None):
        self.changed_callback()
        if note:
            self._say(note)

    def _on_wave_edited(self, mark_id, onset, offset):
        try:
            self.controller.update_marking(mark_id, merge=False, onset=onset, offset=offset)
        except Exception as exc:
            self._say(str(exc))
            return
        self._selected_mark = mark_id
        self._after_change()

    def _on_focus_cleared(self):
        self._settle(self._selected_mark)
        self._selected_mark = None
        self._reload_lanes()
        self._reload_selection_row()

    def _on_mark_created(self, lane_id, onset, offset):
        rec = self._recording()
        if rec is None:
            return
        if lane_id == UNRESOLVED:
            self._say("Неразобранным меткам нужно назначить класс")
            return
        try:
            mark = self.controller.add_marking(rec.id, lane_id, onset, offset, merge=False)
        except Exception as exc:
            self._say(str(exc))
            return
        self._focus_on(mark.id)
        self._repair_selection_after_create(mark.id, lane_id, onset, offset)
        self._after_change("Фрагмент создан")

    def _on_mark_changed(self, mark_id, lane_id, onset, offset):
        rec = self._recording()
        if rec is None:
            return
        if lane_id == UNRESOLVED:
            self._say("Неразобранной метке нельзя назначить перенос сюда — сначала выберите класс")
            self._reload_lanes()
            return
        try:
            self.controller.update_marking(mark_id, merge=False, representative_id=lane_id,
                                           onset=onset, offset=offset)
        except Exception as exc:
            self._say(str(exc))
            return
        self._selected_mark = mark_id if self.controller.project.find_marking(mark_id) else None
        # Перетаскивание на фрагмент того же класса склеивает сразу, а не «когда-нибудь».
        self._settle(mark_id)
        if self.controller.project.find_marking(mark_id) is None:
            survivor = None
            for mark in self.controller.project.markings_of(rec.id):
                if (mark.representative_id == lane_id
                        and mark.onset <= onset + 1e-6 and mark.offset >= offset - 1e-6):
                    survivor = mark.id
                    break
            self._selected_mark = survivor
        self._after_change()

    def _on_mark_copied(self, source_id, lane_id, onset, offset):
        rec = self._recording()
        source = self.controller.project.find_marking(source_id)
        if rec is None or source is None:
            return
        try:
            mark = self.controller.add_marking(rec.id, lane_id, onset, offset, merge=False,
                                               confidence=source.confidence,
                                               source=source.source, note=source.note)
        except Exception as exc:
            self._say(str(exc))
            return
        self._focus_on(mark.id)
        self._repair_selection_after_create(mark.id, lane_id, onset, offset)
        self._after_change("Копия создана")

    def _on_mark_selected(self, mark_id):
        self._focus_on(mark_id)

    def _on_mark_activated(self, mark_id):
        self._focus_on(mark_id)
        self.play_marking()

    def _on_lane_clicked(self, lane_id):
        start, end = self.wave.selection()
        if end - start >= 0.01:
            self._create_for(lane_id, None, (start, end))

    def _edit_time(self, field, value):
        if self._loading or not self._selected_mark:
            return
        mark = self.controller.project.find_marking(self._selected_mark) \
            if self.controller.is_open else None
        rec = self._recording()
        if mark is None or rec is None or mark.recording_id != rec.id:
            self._reload_selection_row()
            return
        try:
            self.controller.update_marking(self._selected_mark, merge=False,
                                           **{field: float(value)})
        except Exception as exc:
            self._say(str(exc))
            self._reload_selection_row()
            return
        self.changed_callback()

    # ---------- создание ----------

    def _repair_selection_after_create(self, mark_id, lane_id, onset, offset):
        if self.controller.project.find_marking(mark_id) is not None:
            self._selected_mark = mark_id
        else:
            survivor = None
            for mark in self._marks():
                if (mark.representative_id == lane_id
                        and mark.onset <= onset + 1e-6 and mark.offset >= offset - 1e-6):
                    survivor = mark.id
                    break
            self._selected_mark = survivor
        self.wave.set_focus(self._selected_mark)
        self.lanes.set_selected(self._selected_mark)
        self._reload_selection_row()

    def _assign_first_source(self, onset, offset):
        lane = self.lanes.active_lane() or self._first_source()
        if lane is None or lane == UNRESOLVED:
            self._say("Нет классов")
            return
        self._create_for(lane, None, (onset, offset))

    def _create_fragment(self, onset, offset):
        lane = self.lanes.active_lane() or self._first_source()
        if lane is None:
            self._say("Нет классов")
            return
        self._create_for(lane, None, (onset, offset))

    def _create_at(self, time):
        duration = self._audio.duration if self._audio else 0.0
        self._create_fragment(max(0.0, time - 0.25), min(duration, time + 0.25))

    def _create_for(self, lane_id, time=None, span=None):
        rec = self._recording()
        if rec is None or not lane_id or lane_id == UNRESOLVED:
            return
        if span is None:
            duration = self._audio.duration if self._audio else 0.0
            base = self._playhead if time is None else time
            span = (max(0.0, base - 0.25), min(duration, base + 0.25))
        start, end = span
        if end - start < 0.01:
            self._say("Слишком короткий диапазон")
            return
        try:
            mark = self.controller.add_marking(rec.id, lane_id, start, end, merge=False)
        except Exception as exc:
            self._say(str(exc))
            return
        self._focus_on(mark.id)
        self._repair_selection_after_create(mark.id, lane_id, start, end)
        self._after_change("Фрагмент создан")

    def _create_with_class_dialog(self, onset, offset):
        """ПКМ на выделении -> диалог выбора класса -> создание маркинга."""
        if not self.controller.is_open:
            return
        if offset - onset < 0.01:
            self._say("Слишком короткое выделение")
            return
        dialog = PickClassDialog(self.controller, self)
        accepted = dialog.exec() if hasattr(dialog, "exec") else dialog.exec_()
        if not accepted:
            return
        lane_id = dialog.result_id()
        if not lane_id:
            return
        self.lanes.set_active(lane_id)
        self._create_for(lane_id, span=(onset, offset))

    def create_from_selection(self):
        start, end = self.wave.selection()
        if end - start < 0.01:
            self._say("Сначала выделите диапазон")
            return
        self._create_fragment(start, end)

    def duplicate_marking(self, mark_id=None):
        mark_id = mark_id or self._selected_mark
        mark = self.controller.project.find_marking(mark_id) if mark_id else None
        rec = self._recording()
        if mark is None or rec is None or mark.recording_id != rec.id:
            return
        target = mark.representative_id
        if self.controller.project.find_representative(target) is None:
            self._say("У метки не выбран класс")
            return
        duration = float(rec.duration_s or (self._audio.duration if self._audio else 0.0))
        length = mark.offset - mark.onset
        onset = offset = None
        if duration <= 0 or mark.offset + length <= duration + 1e-6:
            onset, offset = mark.offset, mark.offset + length
        elif mark.onset - length >= -1e-6:
            onset, offset = max(0.0, mark.onset - length), mark.onset
        if onset is None:
            self._say("Недостаточно места для копии в этой записи")
            return
        try:
            new_mark = self.controller.add_marking(rec.id, target, onset, offset,
                                                   merge=False, confidence=mark.confidence,
                                                   source=mark.source, note=mark.note)
        except Exception as exc:
            self._say(str(exc))
            return
        self.lanes.set_active(target)
        self._focus_on(new_mark.id)
        self._after_change("Дублирован рядом: {:.3f}–{:.3f} с".format(onset, offset))

    def copy_marking(self):
        mark = self.controller.project.find_marking(self._selected_mark) \
            if self._selected_mark else None
        if mark is None:
            return
        self._clipboard = {"onset": mark.onset, "offset": mark.offset}
        self._say("Скопировано {:.3f} → {:.3f} с".format(mark.onset, mark.offset))

    def paste_marking(self):
        lane = self.lanes.active_lane() or self._first_source()
        if lane:
            self._paste_into(lane)

    def _paste_into(self, lane_id):
        if not self._clipboard or lane_id == UNRESOLVED:
            return
        length = self._clipboard["offset"] - self._clipboard["onset"]
        duration = self._audio.duration if self._audio else 0.0
        onset = max(0.0, min(self._playhead, max(0.0, duration - length)))
        self._create_for(lane_id, None, (onset, onset + length))

    def delete_marking(self, mark_id=None):
        mark_id = mark_id or self._selected_mark
        if not mark_id or not self.controller.is_open:
            return
        rec = self._recording()
        mark = self.controller.project.find_marking(mark_id)
        if mark is None or rec is None or mark.recording_id != rec.id:
            self._selected_mark = None
            self._reload_selection_row()
            return
        removed = self.controller.delete_markings([mark_id])
        if not removed:
            return
        if self._selected_mark == mark_id:
            self._selected_mark = None
        self._after_change("Фрагмент удалён")

    def clear_recording(self):
        rec = self._recording()
        if rec is None:
            return
        self.controller.clear_markings(rec.id)
        self._selected_mark = None
        self._after_change("Разметка очищена")

    def auto_fill_dialog(self, lane_id=None):
        rec = self._recording()
        lane = lane_id or self.lanes.active_lane()
        if rec is None or lane is None or self._audio is None:
            return
        if lane == UNRESOLVED:
            self._say("Для неразобранной метки автозаполнение недоступно")
            return
        rep = self.controller.project.find_representative(lane)
        if rep is None:
            self._say("Класс не найден")
            return
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("Автозаполнение")
        layout = QtWidgets.QVBoxLayout(dialog)
        form = QtWidgets.QFormLayout()
        threshold = QtWidgets.QDoubleSpinBox()
        threshold.setRange(0.005, 0.90)
        threshold.setDecimals(3)
        threshold.setValue(0.060)
        min_dur = QtWidgets.QDoubleSpinBox()
        min_dur.setRange(0.02, 5.0)
        min_dur.setDecimals(2)
        min_dur.setValue(0.12)
        form.addRow("Класс:", QtWidgets.QLabel(rep.name if rep else lane))
        form.addRow("Порог:", threshold)
        form.addRow("Мин. длительность, с:", min_dur)
        layout.addLayout(form)
        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        accepted = dialog.exec() if hasattr(dialog, "exec") else dialog.exec_()
        if accepted:
            intervals = energy_intervals(self._audio.data, self._audio.sample_rate,
                                         threshold=threshold.value(),
                                         min_duration=min_dur.value(), min_gap=0.10)
            if not intervals:
                self._say("Активность не найдена")
                return
            try:
                count = self.controller.add_markings_bulk(rec.id, lane, intervals)
            except Exception as exc:
                self._say(str(exc))
                return
            self.lanes.set_active(lane)
            self._after_change("Добавлено интервалов: {}".format(count))

    def delete_recording(self, rec_id=None):
        rec = self.controller.project.find_recording(rec_id) if rec_id else self._recording()
        if rec is None:
            return
        self.controller.delete_recordings([rec.id])
        self._recording_id = None
        self._audio_key = None
        self._selected_mark = None
        self._after_change("Запись удалена")

    # ---------- наборы и метки ----------

    def _update_pending(self):
        pending = self.controller.pending_labels() if self.controller.is_open else []
        total = sum(item["count"] for item in pending)
        self.btn_pending.setVisible(bool(pending))
        if pending:
            self.btn_pending.setText("{} меток ждут класс".format(total))

    def open_mapping(self):
        if not self.controller.is_open:
            return
        pending = self.controller.pending_labels()
        if not pending:
            self._say("Новых меток нет")
            return
        progress = QtWidgets.QProgressDialog("Подготовка сопоставления меток…", "", 0, 0, self)
        progress.setWindowTitle("acustic")
        progress.setWindowModality(Qt.WindowModal)
        progress.setCancelButton(None)
        progress.setMinimumDuration(0)
        progress.show()
        QtWidgets.QApplication.processEvents()
        try:
            dialog = MappingDialog(self.controller, pending, self)
        finally:
            progress.close()
        accepted = dialog.exec() if hasattr(dialog, "exec") else dialog.exec_()
        if not accepted:
            self._say("Метки остались неразобранными — их видно на серой дорожке")
            return
        remember = dialog.remember_mapping()
        applied = 0
        for row in dialog.results():
            rep = self.controller.resolve_label(row["label"], row["rep_name"],
                                                row["class_id"], row["new_class_name"],
                                                remember=remember)
            if rep is not None:
                applied += 1
        self.changed_callback()
        self._say("Сопоставлено меток: {}".format(applied))

    def add_collection_folder(self):
        if not self.controller.is_open:
            return
        folder = QtWidgets.QFileDialog.getExistingDirectory(self, "Папка с записями")
        if not folder:
            return
        collection = self.controller.collection_for_folder(Path(folder))
        self._import_paths([folder], collection_id=collection.id)
        for row in range(self.collections_list.count()):
            item = self.collections_list.item(row)
            if item.data(Qt.UserRole) == collection.id:
                self.collections_list.blockSignals(True)
                self.collections_list.setCurrentRow(row)
                self.collections_list.blockSignals(False)
                break
        self._audio_key = None
        self.refresh()


    def _collections_menu(self, point):
        item = self.collections_list.itemAt(point)
        menu = QtWidgets.QMenu(self)
        menu.addAction("Добавить папку…", self.add_collection_folder)
        if item is not None and item.data(Qt.UserRole):
            collection_id = item.data(Qt.UserRole)
            menu.addSeparator()
            menu.addAction("Переименовать", lambda: self.rename_collection(collection_id))
            menu.addAction("Перепривязать папку", lambda: self.relink_collection(collection_id))
            menu.addAction("Открыть папку", lambda: self.open_collection_folder(collection_id))
            menu.addSeparator()
            menu.addAction("Убрать набор, записи оставить",
                           lambda: self.remove_collection(collection_id, False))
            menu.addAction("Убрать набор вместе с записями",
                           lambda: self.remove_collection(collection_id, True))
        _exec_menu(menu)

    def rename_collection(self, collection_id):
        collection = self.controller.project.find_collection(collection_id)
        if collection is None:
            return
        name, ok = QtWidgets.QInputDialog.getText(self, "Название набора",
                                                  "Название:", text=collection.name)
        if not ok or not name.strip():
            return
        self.controller.rename_collection(collection_id, name.strip())
        self.changed_callback()

    def remove_collection(self, collection_id, with_recordings):
        collection = self.controller.project.find_collection(collection_id)
        if collection is None:
            return
        count = len(self.controller.recordings_of_collection(collection_id))
        text = ("Убрать набор «{}»?\n\nЗаписей в нём: {}.\n".format(collection.name, count) +
                ("Они будут удалены вместе с разметкой." if with_recordings
                 else "Записи останутся и перейдут в первый набор."))
        if not yes_no(self, "Удаление набора", text):
            return
        self.controller.remove_collection(collection_id, with_recordings)
        self._audio_key = None
        self.changed_callback()

    def open_collection_folder(self, collection_id):
        collection = self.controller.project.find_collection(collection_id)
        if collection is None:
            return
        root = self.controller.collection_root(collection)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(root)))

    def relink_collection(self, collection_id=None):
        collection_id = collection_id or self._active_collection()
        if not collection_id:
            return
        folder = QtWidgets.QFileDialog.getExistingDirectory(self, "Новая папка набора")
        if not folder:
            return
        result = self.controller.relink_collection(collection_id, folder)
        self.changed_callback()
        if result["missing"]:
            self._say("Набор перепривязан, недоступных файлов: {}".format(result["missing"]))
        else:
            self._say("Набор перепривязан")

    def revert_original(self, rec_id=None):
        rec_id = rec_id or self._recording_id
        if not rec_id:
            return
        try:
            stats = self.controller.revert_to_original(rec_id)
        except Exception as exc:
            self._say(str(exc))
            return
        self._selected_mark = None
        self._audio_key = None
        self.changed_callback()
        self._say("Исходная разметка возвращена: {} отметок".format(stats["added"]))
        if self.controller.pending_labels():
            self.open_mapping()

    def reread_csv(self, rec_id=None):
        rec_id = rec_id or self._recording_id
        if not rec_id:
            return
        try:
            stats = self.controller.reread_sidecar(rec_id)
        except Exception as exc:
            self._say(str(exc))
            return
        self._selected_mark = None
        self.changed_callback()
        self._say("CSV перечитан: {} отметок".format(stats["added"]))
        if self.controller.pending_labels():
            self.open_mapping()

    # ---------- звук ----------

    def play_selection(self):
        rec = self._recording()
        if rec is None or self._audio is None:
            return
        if self.player.playing:
            self.player.stop()
            return
        start, end = self.wave.selection()
        path = self.controller.resolve_recording_path(rec)
        if self._playhead >= self._audio.duration - 0.02:
            self._reset_playhead()
        if end - start >= 0.01:
            self.player.play(path, start=start, end=end, loop=self.loop_check.isChecked())
        else:
            self.player.play(path, start=self._playhead, end=self._audio.duration,
                             loop=self.loop_check.isChecked())

    def play_marking(self):
        rec = self._recording()
        mark = self.controller.project.find_marking(self._selected_mark) \
            if self._selected_mark else None
        if rec is None or mark is None:
            return
        self._playhead = mark.onset
        self.wave.set_playhead(mark.onset)
        self.lanes.set_playhead(mark.onset)
        self.player.play(self.controller.resolve_recording_path(rec),
                         start=mark.onset, end=mark.offset, loop=self.loop_check.isChecked())

    def undo(self):
        if not self._trigger_window("act_undo"):
            if self.controller.undo():
                self.changed_callback()

    def redo(self):
        if not self._trigger_window("act_redo"):
            if self.controller.redo():
                self.changed_callback()

    def _nudge(self, delta):
        if _editing_focus() or not self._selected_mark:
            return
        rec = self._recording()
        mark = self.controller.project.find_marking(self._selected_mark)
        if mark is None or rec is None or mark.recording_id != rec.id:
            return
        duration = float(self._audio.duration) if self._audio is not None else float(rec.duration_s or 0.0)
        delta = float(delta)
        if duration > 0:
            delta = max(-mark.onset, min(duration - mark.offset, delta))
        if abs(delta) < 1e-9:
            return
        try:
            self.controller.update_marking(mark.id, merge=False, onset=mark.onset + delta,
                                           offset=mark.offset + delta)
        except Exception as exc:
            self._say(str(exc))
            return
        self.changed_callback()

    def shutdown(self):
        self._settle(self._selected_mark)
        self.player.stop()

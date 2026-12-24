# -*- coding: utf-8 -*-
"""Кнопка «Звук» и ползунок громкости. Привязывается к плееру окна."""

from ..qt import QtWidgets, QtCore, Qt
from . import icons, theme


class VolumeControl(QtWidgets.QWidget):
    def __init__(self, player=None, parent=None):
        super().__init__(parent)
        self._player = None
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.button = QtWidgets.QToolButton()
        self.button.setCheckable(True)
        self.button.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.button.setIconSize(QtCore.QSize(18, 18))
        layout.addWidget(self.button)
        self.slider = QtWidgets.QSlider(Qt.Horizontal)
        self.slider.setRange(0, 100)
        self.slider.setFixedWidth(110)
        layout.addWidget(self.slider)
        self.button.toggled.connect(self._on_mute)
        self.slider.valueChanged.connect(self._on_volume)
        theme.NOTIFIER.changed.connect(lambda *_: self._apply_icon())
        self.bind(player)
        self._apply_icon()

    def bind(self, player):
        if player is None:
            return
        if player is not self._player:
            if self._player is not None:
                for signal, slot in ((self._player.volumeChanged, self._sync_from_player),
                                     (self._player.mutedChanged, self._sync_from_player)):
                    try:
                        signal.disconnect(slot)
                    except Exception:
                        pass
            self._player = player
            player.volumeChanged.connect(self._sync_from_player)
            player.mutedChanged.connect(self._sync_from_player)
        self._sync_from_player()

    def _sync_from_player(self, *_):
        player = self._player
        if player is None:
            return
        self.button.blockSignals(True)
        self.slider.blockSignals(True)
        self.button.setChecked(not player.muted())
        self.slider.setValue(int(round(player.volume() * 100)))
        self.button.blockSignals(False)
        self.slider.blockSignals(False)
        self.button.setEnabled(player.available)
        self.slider.setEnabled(player.available and player.supports_volume)
        if not player.available:
            self.button.setToolTip(player.error_text or "нет аудио-бэкенда")
            self.slider.setToolTip("Звук недоступен")
        else:
            self.slider.setToolTip("Громкость прослушивания")
        self._apply_icon()

    def _apply_icon(self):
        on = self.button.isChecked()
        self.button.setIcon(icons.icon("sound" if on else "mute",
                                       "accent" if on else "muted"))
        if self._player is not None and self._player.available:
            self.button.setToolTip("Выключить звук" if on else "Включить звук")

    def _on_mute(self, checked):
        if self._player is not None:
            self._player.set_muted(not checked)
        self._apply_icon()

    def _on_volume(self, value):
        if self._player is not None:
            self._player.set_volume(value / 100.0)

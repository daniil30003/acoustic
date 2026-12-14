# -*- coding: utf-8 -*-
"""Токены двух тем и сборка QSS. Без Qt — пригодно для тестов."""

from string import Template

LIGHT = {
    "name": "light", "is_dark": False,
    "bg": "#eef1f7", "surface": "#ffffff", "surface_alt": "#f5f7fc", "overlay": "#ffffff",
    "border": "#d7dbe4", "border_strong": "#bcc3d1",
    "text": "#1b2130", "muted": "#5b6478", "faint": "#98a0b0",
    "accent": "#1f6feb", "accent_text": "#ffffff", "accent_soft": "#e7f0ff",
    "success": "#15803d", "warning": "#b45309", "danger": "#c02626", "info": "#0e7490",
    "plot_bg": "#ffffff", "plot_fg": "#4a5468", "wave": "#1f6feb",
    "grid": "#e8ebf2", "ruler_bg": "#f4f6fb", "ruler_text": "#6c7484", "ruler_line": "#d3d8e3",
    "playhead": "#d92d20",
    "lane_even": "#ffffff", "lane_odd": "#f5f7fc", "lane_head": "#f0f2f8", "lane_line": "#e3e6ee",
    "scroll_track": "#eceff5", "scroll_thumb": "#a3adc2", "scroll_hover": "#1f6feb",
    "sel_alpha": 34, "wave_fill_alpha": 70, "mark_idle": 28, "mark_active": 86,
    "lane_sel": 215, "lane_active": 170, "lane_idle": 120,
    "classes": ["#1f6feb", "#c2410c", "#15803d", "#7c3aed",
                "#b91c1c", "#0e7490", "#a16207", "#be185d"],
}

DARK = {
    "name": "dark", "is_dark": True,
    "bg": "#0f1319", "surface": "#161b23", "surface_alt": "#1b212b", "overlay": "#202733",
    "border": "#2a323f", "border_strong": "#3c4657",
    "text": "#e6ebf5", "muted": "#95a1b8", "faint": "#6b7688",
    "accent": "#4c8dff", "accent_text": "#0b1220", "accent_soft": "#1c2a44",
    "success": "#3ddc84", "warning": "#ffb020", "danger": "#ff5c5c", "info": "#22d3ee",
    "plot_bg": "#12171f", "plot_fg": "#93a0b6", "wave": "#4c8dff",
    "grid": "#222a35", "ruler_bg": "#141a22", "ruler_text": "#8b97ad", "ruler_line": "#2c3542",
    "playhead": "#ff5c5c",
    "lane_even": "#171d26", "lane_odd": "#141a22", "lane_head": "#1a212b", "lane_line": "#242c38",
    "scroll_track": "#141a22", "scroll_thumb": "#3a4658", "scroll_hover": "#4c8dff",
    "sel_alpha": 48, "wave_fill_alpha": 95, "mark_idle": 42, "mark_active": 112,
    "lane_sel": 232, "lane_active": 190, "lane_idle": 140,
    "classes": ["#4c8dff", "#ff8a4c", "#3ddc84", "#a78bfa",
                "#ff5c5c", "#22d3ee", "#ffb020", "#f472b6"],
}


def tokens(name):
    return dict(DARK if name == "dark" else LIGHT)


def class_color(class_id, name="light"):
    palette = tokens(name)["classes"]
    if not class_id:
        return tokens(name)["muted"]
    return palette[sum(ord(c) for c in str(class_id)) % len(palette)]


def on_color(hex_color):
    """Читаемый цвет текста поверх заданного фона."""
    value = str(hex_color).lstrip("#")
    if len(value) != 6:
        return "#ffffff"
    r, g, b = int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)
    luminance = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0
    return "#0d1117" if luminance > 0.6 else "#ffffff"


QSS = Template("""
QWidget { background: $bg; color: $text; }
QMainWindow, QDialog { background: $bg; }
QLabel { background: transparent; }
QLabel[role="muted"] { color: $muted; }
QLabel[role="warn"] { color: $warning; }
QLabel[role="title"] { color: $text; font-weight: 600; }
QToolTip { background: $overlay; color: $text; border: 1px solid $border_strong;
           padding: 4px 7px; }

QMenuBar { background: $surface; border-bottom: 1px solid $border; }
QMenuBar::item { padding: 5px 10px; background: transparent; border-radius: 4px; }
QMenuBar::item:selected { background: $accent_soft; color: $accent; }
QMenu { background: $overlay; border: 1px solid $border_strong; padding: 4px; }
QMenu::item { padding: 6px 24px 6px 12px; border-radius: 4px; }
QMenu::item:selected { background: $accent; color: $accent_text; }
QMenu::item:disabled { color: $faint; }
QMenu::separator { height: 1px; background: $border; margin: 4px 6px; }

QTabWidget::pane { border: 1px solid $border; background: $bg; top: -1px; }
QTabBar::tab { background: $surface_alt; color: $muted; padding: 7px 14px;
               border: 1px solid $border; border-bottom: none;
               border-top-left-radius: 6px; border-top-right-radius: 6px; margin-right: 2px; }
QTabBar::tab:selected { background: $surface; color: $text; border-bottom: 2px solid $accent; }
QTabBar::tab:hover { color: $text; }

QPushButton { background: $surface; color: $text; border: 1px solid $border_strong;
              border-radius: 6px; padding: 5px 12px; }
QPushButton:hover { border-color: $accent; color: $accent; }
QPushButton:pressed { background: $accent_soft; }
QPushButton:disabled { color: $faint; border-color: $border; background: $surface_alt; }
QToolButton { background: transparent; color: $muted; border: 1px solid transparent;
              border-radius: 6px; padding: 4px 9px; }
QToolButton:hover { color: $accent; border-color: $border_strong; }
QToolButton:checked { background: $accent_soft; color: $accent; border-color: $accent; }
QToolButton:disabled { color: $faint; }

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox { background: $surface; color: $text;
    border: 1px solid $border_strong; border-radius: 6px; padding: 4px 8px;
    selection-background-color: $accent; selection-color: $accent_text; }
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus { border-color: $accent; }
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {
    color: $faint; background: $surface_alt; }
QComboBox QAbstractItemView { background: $overlay; color: $text; border: 1px solid $border_strong;
    selection-background-color: $accent; selection-color: $accent_text; outline: none; }

QCheckBox { spacing: 6px; background: transparent; }
QCheckBox::indicator { width: 14px; height: 14px; border: 1px solid $border_strong;
                       border-radius: 3px; background: $surface; }
QCheckBox::indicator:checked { background: $accent; border-color: $accent; }
QCheckBox::indicator:hover { border-color: $accent; }

QGroupBox { border: 1px solid $border; border-radius: 8px; margin-top: 12px;
            padding-top: 8px; background: $surface; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; color: $muted; }

QListWidget, QTreeWidget, QTableWidget, QPlainTextEdit, QTextEdit {
    background: $surface; color: $text; border: 1px solid $border; border-radius: 6px;
    alternate-background-color: $surface_alt; selection-background-color: $accent;
    selection-color: $accent_text; outline: none; }
QListWidget::item, QTreeWidget::item { padding: 4px 6px; border-radius: 4px; }
QListWidget::item:hover, QTreeWidget::item:hover { background: $accent_soft; }
QListWidget::item:selected, QTreeWidget::item:selected, QTableWidget::item:selected {
    background: $accent; color: $accent_text; }
QTableWidget { gridline-color: $border; }
QHeaderView::section { background: $surface_alt; color: $muted; border: none;
    border-right: 1px solid $border; border-bottom: 1px solid $border; padding: 5px 8px; }
QTableCornerButton::section { background: $surface_alt; border: none; }

QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { background: $scroll_track; width: 12px; margin: 0; border-radius: 6px; }
QScrollBar::handle:vertical { background: $scroll_thumb; min-height: 28px;
                             border-radius: 5px; margin: 2px; }
QScrollBar::handle:vertical:hover { background: $scroll_hover; }
QScrollBar:horizontal { background: $scroll_track; height: 12px; margin: 0; border-radius: 6px; }
QScrollBar::handle:horizontal { background: $scroll_thumb; min-width: 44px;
                               border-radius: 5px; margin: 2px; }
QScrollBar::handle:horizontal:hover { background: $scroll_hover; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QSplitter::handle { background: $border; }
QSplitter::handle:vertical { height: 3px; }
QSplitter::handle:horizontal { width: 3px; }
QSplitter::handle:hover { background: $accent; }

QStatusBar { background: $surface; border-top: 1px solid $border; color: $muted; }
QStatusBar::item { border: none; }
QProgressBar { border: 1px solid $border; border-radius: 6px; background: $surface_alt;
               text-align: center; color: $text; }
QProgressBar::chunk { background: $accent; border-radius: 5px; }
QSlider::groove:horizontal { height: 4px; background: $border; border-radius: 2px; }
QSlider::handle:horizontal { width: 12px; margin: -5px 0; background: $accent; border-radius: 6px; }
QSlider::handle:horizontal:disabled { background: $faint; }
""")


def qss(name):
    return QSS.substitute(tokens(name))

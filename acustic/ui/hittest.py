# -*- coding: utf-8 -*-
"""Чистая логика жестов. Без Qt — пригодно для тестов."""


def _span(mark):
    return float(mark["offset"]) - float(mark["onset"])


def pick_mark(marks, time):
    """Верхний фрагмент под курсором: самый узкий, затем активная дорожка."""
    best, best_key = "", None
    for index, mark in enumerate(marks):
        if mark["onset"] <= time <= mark["offset"]:
            key = (_span(mark), 0 if mark.get("active") else 1, -index)
            if best_key is None or key < best_key:
                best_key, best = key, mark["id"]
    return best


def _valid(span):
    return span is not None and (span[1] - span[0]) >= 0.01


def _contains(span, time, eps=1e-6):
    return span[0] - eps <= time <= span[1] + eps


def resolve_double(press_selection, current_selection, time, focused_mark,
                   marks, duration, fallback=0.25):
    """Двойной клик по существующему фрагменту — воспроизвести его.

    Если фрагмента под курсором нет, двойной клик создаёт новый: из выделения
    (press_selection — выделение ДО первого нажатия, первый клик его схлопывает)
    либо диапазоном вокруг точки.
    """
    mark_id = pick_mark(marks, time)
    if mark_id:
        for mark in marks:
            if mark["id"] == mark_id:
                return {"kind": "play", "mark_id": mark_id,
                        "onset": mark["onset"], "offset": mark["offset"]}
    if focused_mark is not None:
        span = (focused_mark["onset"], focused_mark["offset"])
        if _contains(span, time):
            return {"kind": "play", "mark_id": focused_mark["id"],
                    "onset": span[0], "offset": span[1]}
    for span in (press_selection, current_selection):
        if _valid(span) and _contains(span, time):
            return {"kind": "assign", "onset": span[0], "offset": span[1], "mark_id": ""}
    onset = max(0.0, time - fallback)
    offset = min(duration, time + fallback)
    if offset - onset < 0.01:
        onset = max(0.0, min(onset, max(0.0, duration - 0.01)))
        offset = min(duration, onset + 0.01)
    return {"kind": "assign", "onset": onset, "offset": offset, "mark_id": ""}


def menu_actions(has_selection, mark_id="", has_clipboard=False, has_audio=True):
    """Состав контекстного меню волны, по порядку."""
    actions = []
    if mark_id:
        actions += ["play_mark", "select_mark", "separator", "duplicate", "delete"]
    if has_selection:
        actions += ["create_selection", "play_selection"]
    actions += ["create_here"]
    if has_audio:
        actions += ["play_here"]
    if has_clipboard:
        actions += ["paste"]
    actions += ["select_all"]
    if has_selection:
        actions += ["clear_selection"]
    clean = []
    for key in actions:
        if key == "separator" and (not clean or clean[-1] == "separator"):
            continue
        clean.append(key)
    while clean and clean[-1] == "separator":
        clean.pop()
    return clean


def press_action(mark_id, mode, shift, on_ruler, copy=False):
    """Единое правило: пусто -> выделить (протяжкой), занято -> править."""
    if on_ruler:
        return "scrub"
    if shift:
        return "select"
    if mark_id:
        if mode in ("left", "right"):
            return mode
        return "copy" if copy else "move"
    return "select"


def merge_span(marks, lane, onset, offset, ignore=None, tol=0.001):
    """Объединение с фрагментами того же класса — призрак склейки.

    Повторяем проход до стабилизации, чтобы учесть цепочки пересечений.
    """
    a, b, ids = float(onset), float(offset), set()
    changed = True
    while changed:
        changed = False
        for mark in marks:
            if mark.get("lane") != lane or mark["id"] == ignore or mark["id"] in ids:
                continue
            if mark["onset"] <= b + tol and mark["offset"] >= a - tol:
                ids.add(mark["id"])
                new_a, new_b = min(a, mark["onset"]), max(b, mark["offset"])
                if new_a != a or new_b != b:
                    changed = True
                a, b = new_a, new_b
    return a, b, ids

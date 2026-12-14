# -*- coding: utf-8 -*-
"""Чистая логика попаданий. Без Qt — пригодно для тестов."""


def pick_mark(marks, time):
    found = ""
    for mark in marks:
        if mark["onset"] <= time <= mark["offset"]:
            if mark.get("active"):
                return mark["id"]
            found = mark["id"]
    return found


def _valid(span):
    return span is not None and (span[1] - span[0]) >= 0.01


def _contains(span, time, eps=1e-6):
    return span[0] - eps <= time <= span[1] + eps


def resolve_double(press_selection, current_selection, time, focused_mark,
                   marks, duration, fallback=0.25):
    """
    Решение для двойного клика.

    press_selection — выделение, которое было ДО первого нажатия: первый клик
    схлопывает выделение и ставит курсор, поэтому опираться на текущее нельзя.
    """
    for span in (press_selection, current_selection):
        if _valid(span) and _contains(span, time):
            return {"kind": "assign", "onset": span[0], "offset": span[1], "mark_id": ""}

    if focused_mark is not None:
        span = (focused_mark["onset"], focused_mark["offset"])
        if _contains(span, time):
            return {"kind": "focus", "onset": span[0], "offset": span[1],
                    "mark_id": focused_mark["id"]}

    mark_id = pick_mark(marks, time)
    if mark_id:
        return {"kind": "focus", "onset": 0.0, "offset": 0.0, "mark_id": mark_id}

    onset = max(0.0, time - fallback)
    offset = min(duration, time + fallback)
    return {"kind": "assign", "onset": onset, "offset": offset, "mark_id": ""}

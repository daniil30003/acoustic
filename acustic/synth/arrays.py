# -*- coding: utf-8 -*-
"""Микрофонные массивы: локальные координаты, привязка и направление.

Мировые координаты = привязка + поворот(направление) * масштаб * локальные.
Поворот — кратчайшая дуга из +X в заданный вектор, поэтому он детерминирован.
"""

import math

import numpy as np

FORWARD = (1.0, 0.0, 0.0)
NOMINAL_RADIUS = 0.05


def normalize(vector):
    v = np.asarray(vector, dtype=float).reshape(3)
    n = float(np.linalg.norm(v))
    if n <= 1e-12:
        return np.asarray(FORWARD, dtype=float)
    return v / n


def rotation_to(direction):
    """Матрица поворота, переводящая +X в direction (кратчайшая дуга)."""
    b = normalize(direction)
    a = np.asarray(FORWARD, dtype=float)
    v = np.cross(a, b)
    s = float(np.linalg.norm(v))
    c = float(np.dot(a, b))
    if s < 1e-12:
        if c > 0.0:
            return np.eye(3)
        return np.diag([-1.0, -1.0, 1.0])
    vx = np.array([[0.0, -v[2], v[1]],
                   [v[2], 0.0, -v[0]],
                   [-v[1], v[0], 0.0]])
    return np.eye(3) + vx + vx @ vx * ((1.0 - c) / (s * s))


def place_array(positions, anchor, direction=FORWARD, scale=1.0):
    pts = np.asarray(positions, dtype=float).reshape(-1, 3)
    base = np.asarray(anchor, dtype=float).reshape(3)
    rot = rotation_to(direction)
    return (base + (rot @ (pts * float(scale)).T).T).tolist()


def _unit(points):
    pts = np.asarray(points, dtype=float).reshape(-1, 3)
    norms = np.linalg.norm(pts, axis=1)
    peak = float(norms.max()) or 1.0
    return (pts / peak * NOMINAL_RADIUS).tolist()


def presets():
    """Готовые массивы. Радиус 5 см — как в исходных экспериментах."""
    tetra = _unit([[1, 1, 1], [-1, -1, 1], [-1, 1, -1], [1, -1, -1]])
    square = _unit([[1, 1, 0], [-1, 1, 0], [-1, -1, 0], [1, -1, 0]])
    circle = [[NOMINAL_RADIUS * math.cos(2 * math.pi * i / 6),
               NOMINAL_RADIUS * math.sin(2 * math.pi * i / 6), 0.0] for i in range(6)]
    line2 = [[-NOMINAL_RADIUS, 0.0, 0.0], [NOMINAL_RADIUS, 0.0, 0.0]]
    line4 = [[x, 0.0, 0.0] for x in (-0.045, -0.015, 0.015, 0.045)]
    cube = _unit([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)])
    return [
        {"id": "tetra4", "name": "Тетраэдр, 4 микрофона", "positions": tetra},
        {"id": "square4", "name": "Квадрат, 4 микрофона", "positions": square},
        {"id": "circle6", "name": "Круг, 6 микрофонов", "positions": circle},
        {"id": "line2", "name": "Линия, 2 микрофона", "positions": line2},
        {"id": "line4", "name": "Линия, 4 микрофона", "positions": line4},
        {"id": "cube8", "name": "Куб, 8 микрофонов", "positions": cube},
    ]


def preset_by_id(ident):
    for item in presets():
        if item["id"] == ident:
            return item
    return presets()[0]


def validate(positions, direction=FORWARD):
    """Возвращает текст ошибки или пустую строку."""
    try:
        pts = np.asarray(positions, dtype=float).reshape(-1, 3)
    except Exception:
        return "координаты должны быть числами по три на микрофон"
    if pts.shape[0] < 2:
        return "нужно не меньше двух микрофонов"
    if not np.all(np.isfinite(pts)):
        return "в координатах есть нечисловые значения"
    if np.allclose(pts, pts[0]):
        return "все микрофоны в одной точке"
    if float(np.linalg.norm(np.asarray(direction, dtype=float))) <= 1e-12:
        return "вектор направления нулевой"
    return ""


def spec_from_project(project, ident, scale=1.0):
    """Собирает описание массива для рендера из пресета или массива проекта."""
    for item in getattr(project, "mic_arrays", []) or []:
        if item.id == ident:
            return {"name": item.name,
                    "positions": [list(map(float, p)) for p in item.positions],
                    "direction": list(map(float, item.direction or FORWARD)),
                    "anchor": list(map(float, item.anchor)) if item.anchor else [],
                    "scale": float(scale)}
    item = preset_by_id(ident)
    return {"name": item["name"], "positions": item["positions"],
            "direction": list(FORWARD), "anchor": [], "scale": float(scale)}

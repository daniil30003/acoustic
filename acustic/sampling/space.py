# -*- coding: utf-8 -*-
"""Комнаты: размеры, отражение стен, эхо как производная."""

import math
from random import Random

SABINE = 0.161


def room_surface(dims):
    x, y, z = dims
    return 2.0 * (x * y + x * z + y * z)


def room_volume(dims):
    x, y, z = dims
    return x * y * z


def absorption_from_reflect(reflect):
    return max(0.02, min(0.98, 1.0 - float(reflect)))


def absorption_from_t60(dims, t60):
    area = room_surface(dims)
    if area <= 0 or t60 <= 0:
        return 0.3
    return max(0.02, min(0.98, SABINE * room_volume(dims) / (t60 * area)))


def t60_from_absorption(dims, alpha):
    area = room_surface(dims)
    if area <= 0 or alpha <= 0:
        return 0.0
    return SABINE * room_volume(dims) / (area * alpha)


def t60_from_abs6(dims, abs6):
    """T60 по Сабину с площадным усреднением поглощения шести поверхностей.

    abs6: [x0, x1, y0, y1, floor, ceiling] — поглощения (1 - отражение).
    """
    if not abs6 or len(abs6) != 6:
        return t60_from_absorption(dims, float(abs6[0]) if abs6 else 0.0)
    x, y, z = [float(v) for v in dims]
    areas = [y * z, y * z, x * z, x * z, x * y, x * y]
    total_area = sum(areas)
    if total_area <= 0:
        return 0.0
    alpha = sum(float(a) * area for a, area in zip(abs6, areas)) / total_area
    return t60_from_absorption(dims, alpha)


def reflect_from_t60(t60, dims):
    return 1.0 - absorption_from_t60(dims, t60)


def room_cells(room):
    bins = max(1, int(room.bins))
    motions = list(room.motions) or ["static"]
    cells = []
    for i in range(bins):
        for j in range(bins):
            for motion in motions:
                cells.append({
                    "id": "cell_{}_{}_{}".format(i, j, motion),
                    "i": i, "j": j, "motion": motion,
                })
    return cells


def _lerp(a, b, t):
    return a + (b - a) * t


def room_pool(room, seed=0):
    rng = Random(seed)
    bins = max(1, int(room.bins))
    pool = []
    legacy = bool(getattr(room, "use_t60", False))
    for cell in room_cells(room):
        for k in range(max(1, int(room.replicates))):
            ti = (cell["i"] + 0.5) / bins
            tj = (cell["j"] + 0.5) / bins
            dims = [
                round(_lerp(room.x_min, room.x_max, ti) + rng.uniform(-0.15, 0.15), 2),
                round(_lerp(room.y_min, room.y_max, tj) + rng.uniform(-0.15, 0.15), 2),
                round(_lerp(room.z_min, room.z_max, rng.random()) + rng.uniform(-0.05, 0.05), 2),
            ]
            dims = [max(2.2, v) for v in dims]
            if legacy:
                alpha = absorption_from_t60(dims, rng.uniform(room.t60_min, room.t60_max))
                reflect = 1.0 - alpha
                t60 = rng.uniform(room.t60_min, room.t60_max)
            else:
                floor = rng.uniform(min(room.floor_reflect_min, room.floor_reflect_max),
                                    max(room.floor_reflect_min, room.floor_reflect_max))
                ceiling = rng.uniform(min(room.ceiling_reflect_min, room.ceiling_reflect_max),
                                      max(room.ceiling_reflect_min, room.ceiling_reflect_max))
                walls = rng.uniform(min(room.reflect_min, room.reflect_max),
                                    max(room.reflect_min, room.reflect_max))
                reflect = walls
                abs6 = [round(absorption_from_reflect(walls), 4)] * 4 + [
                    round(absorption_from_reflect(floor), 4),
                    round(absorption_from_reflect(ceiling), 4)]
                alpha = sum(abs6) / 6.0
                t60 = t60_from_abs6(dims, abs6)
            pool.append({
                "id": "{}_r{}".format(cell["id"], k),
                "cell": cell["id"],
                "motion": cell["motion"],
                "dims": dims,
                "reflect": round(reflect, 3),
                "t60": round(t60, 3),
                "abs6": ([round(alpha, 4)] * 6 if legacy else abs6),
            })
    return pool

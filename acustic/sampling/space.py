# -*- coding: utf-8 -*-
"""
Пространство комнат.

Диапазоны габаритов и T60 нарезаются на бины, каждый бин комбинируется с типом
движения — получается ячейка. Из ячеек строится пул конкретных комнат с
репликами. Пул конечный, поэтому предподсчёт акустики можно амортизировать,
а покрытие ячеек — измерить.
"""

import math
from random import Random


def room_cells(room):
    bins = max(1, int(room.bins))
    motions = list(room.motions) or ["static"]
    cells = []
    for i in range(bins):
        for j in range(bins):
            for motion in motions:
                cells.append({
                    "id": "c{}{}{}".format(i, j, motion),
                    "size_bin": i,
                    "t60_bin": j,
                    "motion": motion,
                })
    return cells


def _pick(rng, low, high, bin_index, bins):
    low = float(low)
    high = float(high)
    if high <= low:
        return low
    width = (high - low) / float(bins)
    return low + width * (bin_index + rng.random())


def absorption_from_t60(dims, t60):
    volume = dims[0] * dims[1] * dims[2]
    surface = 2.0 * (dims[0] * dims[1] + dims[0] * dims[2] + dims[1] * dims[2])
    if surface <= 0 or t60 <= 0:
        return 0.2
    value = 0.161 * volume / (surface * t60)
    return min(0.85, max(0.02, value))


def room_from_cell(cell, room, rng):
    bins = max(1, int(room.bins))
    dims = [
        _pick(rng, room.x_min, room.x_max, cell["size_bin"], bins),
        _pick(rng, room.y_min, room.y_max, cell["size_bin"], bins),
        _pick(rng, room.z_min, room.z_max, cell["size_bin"], bins),
    ]
    t60 = _pick(rng, room.t60_min, room.t60_max, cell["t60_bin"], bins)
    base = absorption_from_t60(dims, t60)
    abs6 = [
        base, base * 1.1, base, base * 0.9,
        min(0.9, base * 1.6), min(0.9, base * 1.9),
    ]
    return {
        "cell": cell["id"],
        "motion": cell["motion"],
        "dims": [round(v, 3) for v in dims],
        "t60": round(t60, 3),
        "absorption": round(base, 4),
        "abs6": [round(v, 4) for v in abs6],
    }


def room_pool(room, seed=0):
    cells = room_cells(room)
    replicates = max(1, int(room.replicates))
    pool = []
    for index, cell in enumerate(cells):
        for rep in range(replicates):
            rng = Random(int(seed) + 9001 + index * 37 + rep * 101)
            entry = room_from_cell(cell, room, rng)
            entry["id"] = "{}_{}".format(cell["id"], rep)
            pool.append(entry)
    return pool

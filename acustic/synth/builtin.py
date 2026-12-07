# -*- coding: utf-8 -*-
"""
Встроенный CPU-движок: метод зеркальных источников для прямоугольной комнаты.

Зависит только от numpy. Работает на любой машине, включая Astra без GPU.
Ранние отражения считаются зеркальными источниками до заданного порядка,
поздний хвост — статистической моделью с затуханием по Сэбину.
"""

import math

import numpy as np

from .base import Engine, SPEED_OF_SOUND, clamp


class BuiltinIsmEngine(Engine):
    id = "builtin"
    title = "Встроенный ISM (CPU)"
    gpu = False
    description = ("Метод зеркальных источников и статистический поздний хвост. "
                   "Только numpy, без внешних зависимостей и без GPU.")

    def params_schema(self):
        return [
            {"key": "max_order", "label": "Порядок отражений", "min": 1, "max": 3, "step": 1},
            {"key": "tail_density", "label": "Плотность хвоста, 1/с", "min": 200, "max": 8000, "step": 100},
        ]

    def available(self):
        return True

    def impulse_response(self, source, mic, room, sample_rate, ir_duration, params):
        dims = [float(v) for v in room["dims"]]
        abs6 = [float(v) for v in room.get("abs6", [0.2] * 6)]
        order = int(params.get("max_order", 2))
        tail_density = float(params.get("tail_density", 2600))
        n = max(64, int(ir_duration * sample_rate))
        ir = np.zeros(n, dtype=np.float32)

        beta = [math.sqrt(clamp(1.0 - a, 0.01, 0.995)) for a in abs6]

        for nx in range(-order, order + 1):
            for ny in range(-order, order + 1):
                for nz in range(-order, order + 1):
                    for sx in (0, 1):
                        for sy in (0, 1):
                            for sz in (0, 1):
                                px = 2 * nx * dims[0] + (-source[0] if sx else source[0])
                                py = 2 * ny * dims[1] + (-source[1] if sy else source[1])
                                pz = 2 * nz * dims[2] + (-source[2] if sz else source[2])
                                kx0 = abs(nx - sx); kx1 = abs(nx)
                                ky0 = abs(ny - sy); ky1 = abs(ny)
                                kz0 = abs(nz - sz); kz1 = abs(nz)
                                if kx0 + kx1 + ky0 + ky1 + kz0 + kz1 > order:
                                    continue
                                dx = px - mic[0]; dy = py - mic[1]; dz = pz - mic[2]
                                dist = math.sqrt(dx * dx + dy * dy + dz * dz)
                                index = int(round(dist / SPEED_OF_SOUND * sample_rate))
                                if index < 0 or index >= n or dist < 1e-4:
                                    continue
                                amp = (beta[0] ** kx0) * (beta[1] ** kx1) \
                                    * (beta[2] ** ky0) * (beta[3] ** ky1) \
                                    * (beta[4] ** kz0) * (beta[5] ** kz1)
                                ir[index] += amp / (4.0 * math.pi * dist)

        mean_abs = sum(abs6) / 6.0
        volume = dims[0] * dims[1] * dims[2]
        surface = 2.0 * (dims[0] * dims[1] + dims[0] * dims[2] + dims[1] * dims[2])
        t60 = clamp(0.161 * volume / (surface * max(0.02, mean_abs)), 0.12, 4.0)
        decay = 6.91 / t60
        start = int(0.045 * sample_rate)
        rng = np.random.RandomState(int(params.get("seed", 7)) & 0x7FFFFFFF)
        count = int(tail_density * ir_duration)
        times = 0.045 + rng.random_sample(count) * max(0.0, ir_duration - 0.045)
        indices = (times * sample_rate).astype(np.int64)
        amps = (rng.random_sample(count) * 2 - 1) * np.exp(-decay * times) \
            * 0.055 * np.sqrt(0.05 / np.maximum(0.02, times))
        mask = (indices >= start) & (indices < n)
        np.add.at(ir, indices[mask], amps[mask].astype(np.float32))

        state = 0.0
        for i in range(start, n):
            state += (ir[i] - state) * 0.38
            ir[i] = state

        peak = float(np.max(np.abs(ir))) if n else 0.0
        if peak > 0:
            ir *= (0.72 / peak)
        return ir

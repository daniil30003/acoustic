# -*- coding: utf-8 -*-
"""Общий интерфейс движков синтеза и геометрия массива."""

import math

SPEED_OF_SOUND = 343.0


def tetrahedron_mics(center, radius):
    k = radius / math.sqrt(3.0)
    offsets = [(k, k, k), (k, -k, -k), (-k, k, -k), (-k, -k, k)]
    return [[center[0] + o[0], center[1] + o[1], center[2] + o[2]] for o in offsets]


def clamp(value, low, high):
    return min(high, max(low, value))


def fft_convolve(signal, kernel):
    import numpy as np
    n = len(signal) + len(kernel) - 1
    size = 1
    while size < n:
        size <<= 1
    spectrum = np.fft.rfft(signal, size) * np.fft.rfft(kernel, size)
    return np.fft.irfft(spectrum, size)[:n]


class Engine:
    id = "base"
    title = "base"
    gpu = False
    description = ""
    reason = ""

    def params_schema(self):
        return []

    def available(self):
        return True

    def impulse_response(self, source, mic, room, sample_rate, ir_duration, params):
        raise NotImplementedError

    def describe(self):
        state = "доступен" if self.available() else "недоступен"
        text = "{} — {}".format(self.title, state)
        if not self.available() and self.reason:
            text += ": " + self.reason
        return text

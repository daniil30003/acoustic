# -*- coding: utf-8 -*-
"""Авто-интервалы по энергии сигнала."""

import numpy as np


def energy_intervals(data, sample_rate, threshold=0.06, min_duration=0.12,
                     min_gap=0.10, frame_ms=20):
    if data is None or data.size == 0 or sample_rate <= 0:
        return []
    peak = float(np.max(np.abs(data)))
    if peak <= 1e-9:
        return []
    level = peak * float(threshold)
    frame = max(1, int(sample_rate * float(frame_ms) / 1000.0))
    frames = int(data.size // frame)
    if frames == 0:
        return [(0.0, round(data.size / float(sample_rate), 3))] if peak > level else []

    env = np.max(np.abs(data[: frames * frame].reshape(frames, frame)), axis=1)
    active = env > level

    runs = []
    i = 0
    while i < frames:
        if active[i]:
            j = i
            while j < frames and active[j]:
                j += 1
            runs.append([i * frame / float(sample_rate), j * frame / float(sample_rate)])
            i = j
        else:
            i += 1

    merged = []
    for start, end in runs:
        if merged and start - merged[-1][1] < float(min_gap):
            merged[-1][1] = end
        else:
            merged.append([start, end])

    return [(round(s, 3), round(e, 3)) for s, e in merged if (e - s) >= float(min_duration)]

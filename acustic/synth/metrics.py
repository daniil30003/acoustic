# -*- coding: utf-8 -*-
"""Метрики импульсного отклика для сравнения движков. Без Qt."""

import numpy as np

SPEED_OF_SOUND = 343.0


def envelope(rir, fs, win_ms=5.0):
    """Короткооконная RMS-огибающая: устойчивее, чем сырые отсчёты."""
    x = np.asarray(rir, dtype=float).ravel()
    win = max(1, int(float(fs) * float(win_ms) / 1000.0))
    n = (x.size // win) * win
    if n == 0:
        return np.abs(x)
    return np.sqrt((x[:n].reshape(-1, win) ** 2).mean(axis=1))


def first_arrival(rir, fs, threshold=0.02):
    x = np.abs(np.asarray(rir, dtype=float).ravel())
    if x.size == 0 or float(x.max()) <= 0.0:
        return None
    idx = int(np.argmax(x >= threshold * float(x.max())))
    return idx / float(fs)


def decay_t60(rir, fs):
    """Оценка T60 по интегралу Шрёдера, наклон на участке -5…-25 дБ."""
    x = np.asarray(rir, dtype=float).ravel() ** 2
    if x.size < 32:
        return 0.0
    edc = np.cumsum(x[::-1])[::-1]
    if edc[0] <= 0:
        return 0.0
    db = 10.0 * np.log10(np.maximum(edc / edc[0], 1e-12))
    lo = np.flatnonzero(db <= -5.0)
    hi = np.flatnonzero(db <= -25.0)
    if lo.size == 0 or hi.size == 0:
        return 0.0
    i0, i1 = int(lo[0]), int(hi[0])
    if i1 <= i0 + 2:
        return 0.0
    t = np.arange(i0, i1) / float(fs)
    slope = float(np.polyfit(t, db[i0:i1], 1)[0])
    return float(-60.0 / slope) if slope < 0 else 0.0


def rir_metrics(rir, fs, distance=None):
    x = np.asarray(rir, dtype=float).ravel()
    peak = float(np.max(np.abs(x))) if x.size else 0.0
    rms = float(np.sqrt(np.mean(x * x))) if x.size else 0.0
    arrival = first_arrival(x, fs)
    expected = (float(distance) / SPEED_OF_SOUND) if distance else None
    error = None
    if arrival is not None and expected is not None:
        error = (arrival - expected) * 1000.0
    return {
        "length": int(x.size),
        "peak": peak,
        "rms": rms,
        "first_arrival_ms": None if arrival is None else arrival * 1000.0,
        "expected_first_ms": None if expected is None else expected * 1000.0,
        "arrival_error_ms": error,
        "t60_s": decay_t60(x, fs),
    }


def correlation(a, b, fs):
    """Корреляция огибающих двух RIR разной длины (по общей части)."""
    ea, eb = envelope(a, fs), envelope(b, fs)
    n = min(ea.size, eb.size)
    if n < 4:
        return 0.0
    ea, eb = ea[:n], eb[:n]
    ea = ea - ea.mean()
    eb = eb - eb.mean()
    da, db = float(np.sqrt(ea @ ea)), float(np.sqrt(eb @ eb))
    if da <= 0 or db <= 0:
        return 0.0
    return float((ea @ eb) / (da * db))


def normalize_peak(channels, target=0.89):
    """Только для превью: убирает разницу 1/r между движками."""
    peak = max((float(np.max(np.abs(c))) for c in channels), default=0.0)
    if peak <= 0:
        return [np.asarray(c, dtype=np.float32) for c in channels]
    gain = float(target) / peak
    return [np.clip(np.asarray(c, dtype=float) * gain, -1.0, 1.0).astype(np.float32)
            for c in channels]

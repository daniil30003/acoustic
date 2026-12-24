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


def first_arrival(rir, fs, threshold=0.25):
    """Время первого значимого прихода (пик первого импульса).

    Порог берётся от глобального максимума; находим первое превышение порога,
    затем — максимум связного участка выше порога. Так метрика не срабатывает
    на пре-ринглинг/шумовой хвост перед прямым звуком и не зависит от того,
    что band-limited импульс (sinc-фильтр) начинается раньше своего пика.
    """
    x = np.abs(np.asarray(rir, dtype=float).ravel())
    if x.size == 0 or float(x.max()) <= 0.0:
        return None
    peak = float(x.max())
    above = x >= threshold * peak
    start = int(np.argmax(above))
    end = start
    while end + 1 < x.size and above[end + 1]:
        end += 1
    idx = start + int(np.argmax(x[start:end + 1]))
    return idx / float(fs)


def decay_t60(rir, fs, guard_ms=5.0):
    """Оценка T60 по интегралу Шрёдера, наклон на участке -5…-25 дБ.

    Прямой звук и первые 5 мс после его пика исключаются из интеграла:
    иначе при сильном прямом импульсе EDC скачком уходит ниже -5 дБ, и
    наклон на «сухом» хвосте получается случайным (вплоть до T60 больше
    длительности RIR). Если хвост не успевает затухнуть на 25 дБ до конца
    записи, T60 не определён и возвращается 0.
    """
    raw = np.asarray(rir, dtype=float).ravel()
    if raw.size < 32:
        return 0.0
    arrival = first_arrival(raw, fs)
    if arrival is None:
        return 0.0
    start = int(round(arrival * fs)) + max(1, int(round(float(guard_ms) * fs / 1000.0)))
    if start >= raw.size - 8:
        return 0.0
    x = raw[start:] ** 2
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

# -*- coding: utf-8 -*-
"""Запись многоканального WAV (16 бит PCM) средствами numpy + wave."""

import wave
from pathlib import Path

import numpy as np


def write_wav(path, channels, sample_rate):
    if not channels:
        raise ValueError("Нет каналов для записи")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    count = len(channels)
    arrays = []
    lengths = set()
    for channel in channels:
        arr = np.asarray(channel, dtype=np.float64).ravel()
        lengths.add(arr.size)
        arrays.append(arr)
    if len(lengths) != 1:
        raise ValueError("Длины каналов не совпадают: {}".format(sorted(lengths)))
    length = next(iter(lengths))
    matrix = np.vstack(arrays) if count else np.zeros((0, length))
    if matrix.size and not np.all(np.isfinite(matrix)):
        matrix = np.nan_to_num(matrix, nan=0.0, posinf=1.0, neginf=-1.0)
    pcm = np.rint(np.clip(matrix, -1.0, 1.0) * 32767.0).astype("<i2")
    interleaved = np.ascontiguousarray(pcm.T).tobytes()
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(count)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(interleaved)
    return path

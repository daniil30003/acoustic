# -*- coding: utf-8 -*-
"""Чтение WAV в numpy без внешних зависимостей, кроме numpy."""

import wave
from pathlib import Path

import numpy as np


class WavReadError(Exception):
    pass


class AudioData:
    def __init__(self, data, sample_rate, channels):
        self.data = data
        self.sample_rate = int(sample_rate)
        self.channels = int(channels)

    @property
    def duration(self):
        if self.sample_rate <= 0:
            return 0.0
        return float(self.data.size) / float(self.sample_rate)

    def slice(self, start_s, end_s):
        a = max(0, int(round(start_s * self.sample_rate)))
        b = min(self.data.size, int(round(end_s * self.sample_rate)))
        if b <= a:
            return np.zeros(0, dtype=np.float32)
        return self.data[a:b]


def _pcm_to_float(raw, width):
    if width == 1:
        return (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    if width == 2:
        return np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if width == 3:
        b = np.frombuffer(raw, dtype=np.uint8)
        b = b[: (b.size // 3) * 3].reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        v = np.where(v & 0x800000, v - (1 << 24), v)
        return v.astype(np.float32) / 8388608.0
    if width == 4:
        return np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    raise WavReadError("Неподдерживаемая разрядность: {} байт".format(width))


def read_wav(path):
    path = Path(path)
    if not path.is_file():
        raise WavReadError("Файл не найден: " + str(path))
    try:
        with wave.open(str(path), "rb") as wf:
            channels = wf.getnchannels()
            width = wf.getsampwidth()
            rate = wf.getframerate()
            frames = wf.getnframes()
            raw = wf.readframes(frames)
    except Exception as exc:
        raise WavReadError("Не удалось прочитать WAV: {}".format(exc)) from exc

    if rate <= 0:
        raise WavReadError("Нулевая частота дискретизации")
    if width <= 0 or channels <= 0:
        raise WavReadError("Некорректный формат WAV")
    frame_size = int(width) * int(channels)
    usable_bytes = (len(raw) // frame_size) * frame_size
    raw = raw[:usable_bytes]
    try:
        data = _pcm_to_float(raw, width)
    except WavReadError:
        raise
    except Exception as exc:
        raise WavReadError("Не удалось преобразовать данные WAV: {}".format(exc)) from exc
    if channels > 1:
        usable = (data.size // channels) * channels
        data = data[:usable].reshape(-1, channels).mean(axis=1)
    return AudioData(np.ascontiguousarray(data, dtype=np.float32), rate, channels)

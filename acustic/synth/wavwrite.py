# -*- coding: utf-8 -*-
"""Запись многоканального WAV стандартной библиотекой."""

import wave
from pathlib import Path


def write_wav(path, channels, sample_rate):
    if not channels:
        raise ValueError("Нет каналов для записи")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    count = len(channels)
    length = len(channels[0])
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(count)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        frames = bytearray()
        for i in range(length):
            for c in range(count):
                value = channels[c][i]
                value = -1.0 if value < -1.0 else (1.0 if value > 1.0 else value)
                frames += int(round(value * 32767)).to_bytes(2, "little", signed=True)
        wf.writeframes(bytes(frames))
    return path

# -*- coding: utf-8 -*-
"""Чтение параметров WAV стандартной библиотекой."""

import wave
from pathlib import Path


def read_wav_info(path):
    path = Path(path)
    info = {
        "duration_s": 0.0,
        "sample_rate": 0,
        "channels": 0,
        "sample_width": 0,
        "error": "",
    }
    try:
        with wave.open(str(path), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            info["channels"] = wf.getnchannels()
            info["sample_width"] = wf.getsampwidth()
            info["sample_rate"] = rate
            info["duration_s"] = round(frames / float(rate), 6) if rate else 0.0
    except Exception as exc:
        info["error"] = str(exc)
    return info

# -*- coding: utf-8 -*-
"""Запись стерео-WAV для предпрослушивания."""

import wave


def write_stereo(path, interleaved, sample_rate):
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        frames = bytearray()
        for value in interleaved:
            value = -1.0 if value < -1.0 else (1.0 if value > 1.0 else value)
            frames += int(round(value * 32767)).to_bytes(2, "little", signed=True)
        wf.writeframes(bytes(frames))
    return path

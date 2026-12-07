# -*- coding: utf-8 -*-
"""Опциональный адаптер pyroomacoustics.Unavailable, если пакет не установлен."""

from .base import Engine, SPEED_OF_SOUND

_STATE = {"checked": False, "ok": False, "reason": ""}


def _probe():
    if _STATE["checked"]:
        return
    _STATE["checked"] = True
    try:
        import pyroomacoustics
        _STATE["ok"] = True
    except Exception as exc:
        _STATE["ok"] = False
        _STATE["reason"] = "{}: {}".format(type(exc).__name__, exc)


class PyRoomEngine(Engine):
    id = "pyroomacoustics"
    title = "pyroomacoustics (CPU)"
    gpu = False
    description = "Классическая библиотека ISM. Требует pip install pyroomacoustics."

    def params_schema(self):
        return [
            {"key": "max_order", "label": "Порядок отражений", "min": 1, "max": 6, "step": 1},
        ]

    def available(self):
        _probe()
        return _STATE["ok"]

    @property
    def reason(self):
        _probe()
        return _STATE["reason"]

    def impulse_response(self, source, mic, room, sample_rate, ir_duration, params):
        import numpy as np
        import pyroomacoustics as pra
        dims = [float(v) for v in room["dims"]]
        mean_abs = float(room.get("absorption", 0.2))
        room_obj = pra.ShoeBox(dims, fs=sample_rate,
                               materials=pra.Material(mean_abs),
                               max_order=int(params.get("max_order", 2)))
        room_obj.add_source(list(source))
        room_obj.add_microphone(list(mic))
        room_obj.compute_rir()
        rir = room_obj.rir[0][0]
        n = int(ir_duration * sample_rate)
        out = np.zeros(n, dtype=np.float32)
        take = min(n, len(rir))
        out[:take] = rir[:take]
        peak = float(np.max(np.abs(out))) if take else 0.0
        if peak > 0:
            out *= 0.72 / peak
        return out

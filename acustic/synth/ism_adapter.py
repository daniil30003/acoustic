# -*- coding: utf-8 -*-
"""
Адаптер к существующему движку ism_custom из корня репозитория.

Импортируется лениво. Если пакет или его зависимости отсутствуют,
движок помечается недоступным с причиной, приложение продолжает работать
на встроенном движке.
"""

from .base import Engine

_STATE = {"checked": False, "ok": False, "reason": "", "mod": None}


def _probe():
    if _STATE["checked"]:
        return
    _STATE["checked"] = True
    try:
        import ism_custom
        from ism_custom import build_room, build_table, Tracer, TracingConfig
        _STATE["mod"] = ism_custom
        _STATE["ok"] = True
    except Exception as exc:
        _STATE["ok"] = False
        _STATE["reason"] = "{}: {}".format(type(exc).__name__, exc)


class IsmCustomEngine(Engine):
    id = "ism_custom"
    title = "ISM Custom (CPU, предподсчёт)"
    gpu = False
    description = ("Существующий движок проекта: предподсчёт таблицы путей и быстрый "
                   "онлайн через зеркальные отображения. Требует пакеты core, scene, "
                   "precomputation в корне репозитория.")

    def __init__(self):
        self._cache = {}

    def params_schema(self):
        return [
            {"key": "chunk_positions", "label": "Позиций в батче", "min": 16, "max": 1024, "step": 16},
        ]

    def available(self):
        _probe()
        return _STATE["ok"]

    @property
    def reason(self):
        _probe()
        return _STATE["reason"]

    def _tracers(self, room, sample_rate, params):
        key = (tuple(room["dims"]), round(room.get("absorption", 0.2), 4))
        if key in self._cache:
            return self._cache[key]
        from ism_custom import build_room, build_table, Tracer, TracingConfig
        from core.acoustic_simulator import MicrophoneArray
        import numpy as np
        dims = room["dims"]
        center = np.array([dims[0] / 2, dims[1] / 2, dims[2] / 2], dtype=np.float32)
        array = MicrophoneArray.tetrahedron(center=center, radius=float(params.get("mic_radius", 0.05)))
        cfg = TracingConfig(backend="numpy", chunk_positions=int(params.get("chunk_positions", 256)))
        built = build_room(dims, room.get("absorption", 0.2))
        mics = []
        positions = np.asarray(array.positions, dtype=float)
        count = int(getattr(array, "num_mics", positions.shape[0]))
        mics = [positions[i] for i in range(count)] if positions.shape[0] == count \
            else [positions[:, i] for i in range(count)]
        tracers = []
        for mic in mics:
            geom, table, _dt = build_table(built, mic, None, room.get("absorption", 0.2))
            tracers.append(Tracer(geom, table, mic, cfg))
        self._cache[key] = tracers
        return tracers

    def impulse_response(self, source, mic, room, sample_rate, ir_duration, params):
        raise NotImplementedError("ism_custom отдаёт готовые RIR через rirs()")

    def rirs_for_positions(self, positions, room, sample_rate, ir_duration, params):
        tracers = self._tracers(room, sample_rate, params)
        per_mic = [t.rirs(positions, sample_rate, ir_duration) for t in tracers]
        return per_mic

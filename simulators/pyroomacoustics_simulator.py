# -*- coding: utf-8 -*-
"""Адаптер pyroomacoustics: метод зеркальных источников, поглощение по поверхностям.

Импорт библиотеки необязательный: без неё движок остаётся в реестре, но
доступен() == False с понятной причиной. pyroomacoustics работает на CPU.
"""

import threading

import numpy as np

try:
    import pyroomacoustics as pra
    IMPORT_ERROR = ""
except Exception as exc:  # pragma: no cover - зависит от окружения
    pra = None
    IMPORT_ERROR = "{}: {}".format(type(exc).__name__, exc)

ENGINE_ID = "pyroom"
ENGINE_TITLE = "pyroomacoustics: метод изображений (CPU)"
CONTRACT_VERSION = 1

PARAMS = [
    {"key": "max_order", "label": "Порядок отражений", "kind": "int",
     "min": 1, "max": 20, "step": 1, "default": 10, "target": "simulate"},
]

WALL_KEYS = ("west", "east", "south", "north", "floor", "ceiling")

# pyroomacoustics хранит frac_delay_length и rir_hpf_enable в глобальных
# constants; на время расчёта выставляем их согласованно и восстанавливаем.
_PRA_LOCK = threading.Lock()


def _materials(absorption, abs6):
    if abs6 and len(abs6) == 6:
        return {key: pra.Material(energy_absorption=float(value))
                for key, value in zip(WALL_KEYS, abs6)}
    return pra.Material(energy_absorption=float(absorption))


class _Pra:
    def __init__(self, room_config, mic_array, abs6=None):
        self.room_config = room_config
        self.mic_array = mic_array
        self.abs6 = list(abs6) if abs6 and len(abs6) == 6 else None

    def simulate(self, trajectory, max_order=15, **kwargs):
        fs = trajectory.sample_rate
        x, y, z = self.room_config.dimensions
        room = pra.ShoeBox([float(x), float(y), float(z)], fs=fs,
                           materials=_materials(self.room_config.absorption, self.abs6),
                           max_order=int(max_order),
                           ray_tracing=False, air_absorption=False)
        room.add_microphone_array(pra.MicrophoneArray(self.mic_array.positions.T, fs))
        for position in trajectory.positions:
            room.add_source(np.asarray(position, float).tolist())
        with _PRA_LOCK:
            old_hpf = pra.constants.get("rir_hpf_enable")
            old_fdl = pra.constants.get("frac_delay_length")
            try:
                # Нулевая фаза HPF даёт ненулевой пре-ринглинг с отсчёта 0,
                # а fractional-delay фильтр — фиксированную задержку fdl//2.
                pra.constants.set("rir_hpf_enable", False)
                room.compute_rir()
            finally:
                pra.constants.set("rir_hpf_enable", old_hpf)
                pra.constants.set("frac_delay_length", old_fdl)
        shift = int(old_fdl) // 2
        num_mics = self.mic_array.num_mics
        out = []
        for source in range(len(trajectory.positions)):
            trimmed = []
            for m in range(num_mics):
                rir = np.asarray(room.rir[m][source], dtype=np.float32)
                trimmed.append(rir[shift:] if shift > 0 else rir)
            length = max((len(rir) for rir in trimmed), default=1)
            length = max(1, length)
            step = np.zeros((num_mics, length), dtype=np.float32)
            for m in range(num_mics):
                rir = trimmed[m]
                step[m, :len(rir)] = rir
            out.append(step)
        return out


def create(room_config, mic_array, params=None):
    if pra is None:
        raise RuntimeError("pyroomacoustics недоступен: " + IMPORT_ERROR)
    values = dict(params or {})
    return _Pra(room_config, mic_array, values.get("abs6"))

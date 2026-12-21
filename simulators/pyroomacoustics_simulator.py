# -*- coding: utf-8 -*-
"""Адаптер pyroomacoustics: метод зеркальных источников, поглощение по поверхностям."""

import numpy as np
import pyroomacoustics as pra

ENGINE_ID = "pyroom"
ENGINE_TITLE = "pyroomacoustics: метод изображений (CPU)"
CONTRACT_VERSION = 1

PARAMS = [
    {"key": "max_order", "label": "Порядок отражений", "kind": "int",
     "min": 1, "max": 12, "step": 1, "default": 10, "target": "simulate"},
]

WALL_KEYS = ("west", "east", "south", "north", "floor", "ceiling")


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
        room.compute_rir()
        num_mics = self.mic_array.num_mics
        out = []
        for source in range(len(trajectory.positions)):
            length = max(len(room.rir[m][source]) for m in range(num_mics))
            step = np.zeros((num_mics, length), dtype=np.float32)
            for m in range(num_mics):
                rir = room.rir[m][source]
                step[m, :len(rir)] = rir
            out.append(step)
        return out


def create(room_config, mic_array, params=None):
    values = dict(params or {})
    return _Pra(room_config, mic_array, values.get("abs6"))

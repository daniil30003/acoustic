# -*- coding: utf-8 -*-
"""Адаптер gpuRIR. Импорт честный: нет пакета/CUDA — движок недоступен с причиной."""

import numpy as np

try:
    from utils.cuda_setup import ensure_cuda_dlls
    ensure_cuda_dlls()
except ImportError:
    pass

import gpuRIR

ENGINE_ID = "gpurir"
ENGINE_TITLE = "gpuRIR: гибрид ISM + диффузный хвост (GPU)"
CONTRACT_VERSION = 1

PARAMS = [
    {"key": "max_order", "label": "Отражений (nb_img)", "kind": "int",
     "min": 1, "max": 15, "step": 1, "default": 10, "target": "simulate"},
    {"key": "tdiff", "label": "Переход к диффузии, с", "kind": "float",
     "min": 0.02, "max": 0.5, "step": 0.01, "decimals": 2, "default": 0.1,
     "target": "simulate"},
]


class _Gpu:
    def __init__(self, room_config, mic_array, abs6=None):
        self.room_config = room_config
        self.mic_array = mic_array
        self.abs6 = list(abs6) if abs6 and len(abs6) == 6 else None

    def _beta(self):
        if self.abs6:
            return [1.0 - float(v) for v in self.abs6]
        return [1.0 - float(self.room_config.absorption)] * 6

    def simulate(self, trajectory, max_order=15, **kwargs):
        fs = trajectory.sample_rate
        x, y, z = self.room_config.dimensions
        tmax = float(kwargs.get("tmax", 2.0))
        rir = np.asarray(gpuRIR.simulateRIR(
            room_sz=[float(x), float(y), float(z)], beta=self._beta(),
            pos_src=trajectory.positions.astype(np.float32),
            pos_rcv=self.mic_array.positions.astype(np.float32),
            nb_img=[int(max_order)] * 3, Tmax=tmax, fs=fs,
            Tdiff=float(kwargs.get("tdiff", 0.1)),
            spkr_pattern=kwargs.get("spkr_pattern", "omni"),
            mic_pattern=kwargs.get("mic_pattern", "omni")))
        out = []
        for step in range(trajectory.num_steps):
            if step < rir.shape[0]:
                out.append(rir[step])
            else:
                out.append(np.zeros((self.mic_array.num_mics, int(tmax * fs)),
                                    dtype=np.float32))
        return out


def create(room_config, mic_array, params=None):
    values = dict(params or {})
    abs6 = values.get("abs6")
    return _Gpu(room_config, mic_array, abs6)

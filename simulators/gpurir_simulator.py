# -*- coding: utf-8 -*-
"""Симулятор gpuRIR: гибрид ISM + диффузный хвост (GPU/CUDA).

Импорт gpuRIR не глотается: если пакет или CUDA недоступны, модуль не
загружается и адаптер помечает движок недоступным с понятной причиной.
"""
from typing import List

import numpy as np

from core.acoustic_simulator import (AcousticSimulator, RoomConfig,
                                     MicrophoneArray, SourceTrajectory)

try:
    from utils.cuda_setup import ensure_cuda_dlls
    ensure_cuda_dlls()
except ImportError:
    pass

import gpuRIR


class GpuRIRSimulator(AcousticSimulator):
    """Гибридный метод: точный ISM для ранних отражений + диффузный хвост."""

    def __init__(self, room_config: RoomConfig, mic_array: MicrophoneArray):
        super().__init__(room_config, mic_array)

    def simulate(self, trajectory: SourceTrajectory, max_order: int = 15,
                 **kwargs) -> List[np.ndarray]:
        fs = trajectory.sample_rate
        x, y, z = self.room_config.dimensions
        absorption = self.room_config.absorption

        Tmax = kwargs.get("tmax", 2.0)
        Tdiff = kwargs.get("tdiff", 0.1)
        spkr_pattern = kwargs.get("spkr_pattern", "omni")
        mic_pattern = kwargs.get("mic_pattern", "omni")

        room_sz = [float(x), float(y), float(z)]
        beta = [1.0 - float(absorption)] * 6
        nb_img = [int(max_order)] * 3

        source_positions = trajectory.positions.astype(np.float32)
        mic_positions = self.mic_array.positions.astype(np.float32)

        rir_full = np.asarray(gpuRIR.simulateRIR(
            room_sz=room_sz, beta=beta,
            pos_src=source_positions, pos_rcv=mic_positions,
            nb_img=nb_img, Tmax=Tmax, fs=fs, Tdiff=Tdiff,
            spkr_pattern=spkr_pattern, mic_pattern=mic_pattern))

        all_rirs = []
        for step_idx in range(trajectory.num_steps):
            if step_idx < rir_full.shape[0]:
                all_rirs.append(rir_full[step_idx])
            else:
                all_rirs.append(np.zeros((self.mic_array.num_mics, int(Tmax * fs)),
                                         dtype=np.float32))
        return all_rirs

    def get_name(self) -> str:
        return "gpuRIR (Hybrid ISM + Diffuse)"

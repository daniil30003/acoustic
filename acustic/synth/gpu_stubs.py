# -*- coding: utf-8 -*-
"""GPU-движки. Показываются в реестре, но помечены недоступными с причиной."""

from .base import Engine


class GpuRirStub(Engine):
    id = "gpurir"
    title = "gpuRIR (CUDA)"
    gpu = True
    description = "Нативный CUDA-модуль. Требует GPU-плагин и драйвер NVIDIA."
    reason = ("Плагин не подключён. Установите cupy и gpurir офлайн и запустите мост: "
              "pip install --no-index --find-links ./wheelhouse cupy-cuda12x gpurir; "
              "python -m reverb_bridge --port 8765")

    def available(self):
        return False


class IsmCupyStub(Engine):
    id = "ism_cupy"
    title = "ISM Custom CuPy (GPU)"
    gpu = True
    description = "GPU-бэкенд собственного движка на CuPy."
    reason = "Требуется Python-мост и cupy. См. Настройки → GPU-плагин."

    def available(self):
        return False

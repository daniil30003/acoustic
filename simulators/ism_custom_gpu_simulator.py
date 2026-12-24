# -*- coding: utf-8 -*-
"""Адаптер ism_custom_gpu: тот же алгоритм на cupy. Нет cupy/CUDA — движок недоступен."""

import numpy as np

IMPORT_ERROR = ""
try:
    import cupy as cp
    if cp.cuda.runtime.getDeviceCount() < 1:
        raise RuntimeError("CUDA-устройство не найдено")
except Exception as exc:  # pragma: no cover - зависит от окружения
    cp = None
    IMPORT_ERROR = "{}: {}".format(type(exc).__name__, exc)

ENGINE_ID = "ism_custom_gpu"
ENGINE_TITLE = "ism_custom: предподсчёт + онлайн (GPU, cupy)"
CONTRACT_VERSION = 1

PARAMS = [
    {"key": "patch_size", "label": "Размер патча, м", "kind": "float",
     "min": 0.0, "max": 3.0, "step": 0.1, "decimals": 2, "default": 0.0,
     "target": "create", "zero": "авто"},
    {"key": "energy_threshold", "label": "Порог энергии", "kind": "float",
     "min": 0.0, "max": 0.2, "step": 0.005, "decimals": 3, "default": 0.0,
     "target": "create", "zero": "авто"},
]


def _kwargs(params):
    values = dict(params or {})
    kwargs = {}
    if float(values.get("patch_size") or 0) > 0:
        kwargs["patch_size"] = float(values["patch_size"])
    if float(values.get("energy_threshold") or 0) > 0:
        kwargs["energy_threshold"] = float(values["energy_threshold"])
    abs6 = values.get("abs6")
    if abs6 and len(abs6) == 6:
        kwargs["abs6"] = [float(v) for v in abs6]
    return kwargs


def create(room_config, mic_array, params=None):
    if cp is None:
        raise RuntimeError("ism_custom_gpu недоступен: " + IMPORT_ERROR)
    from ism_custom.config import TracingConfig
    from ism_custom.simulator import ISMSimulator
    kwargs = _kwargs(params)
    return ISMSimulator(room_config, mic_array,
                        config=TracingConfig(backend="cupy"), **kwargs)

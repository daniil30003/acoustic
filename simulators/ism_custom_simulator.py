# -*- coding: utf-8 -*-
"""Адаптер ism_custom (CPU): предподсчёт на каждый микрофон + векторизованный онлайн."""

ENGINE_ID = "ism_custom"
ENGINE_TITLE = "ism_custom: предподсчёт + онлайн (CPU)"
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
    from ism_custom.simulator import ISMSimulator
    return ISMSimulator(room_config, mic_array, **_kwargs(params))

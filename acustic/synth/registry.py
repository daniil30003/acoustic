# -*- coding: utf-8 -*-
"""Реестр движков синтеза."""

from .builtin import BuiltinIsmEngine
from .ism_adapter import IsmCustomEngine
from .pra_adapter import PyRoomEngine
from .gpu_stubs import GpuRirStub, IsmCupyStub

_ENGINES = None


def _build():
    return [BuiltinIsmEngine(), IsmCustomEngine(), PyRoomEngine(), GpuRirStub(), IsmCupyStub()]


def engines():
    global _ENGINES
    if _ENGINES is None:
        _ENGINES = _build()
    return _ENGINES


def get(engine_id):
    for engine in engines():
        if engine.id == engine_id:
            return engine
    return None


def available_ids():
    return [e.id for e in engines() if e.available()]


def default_id():
    ids = available_ids()
    return ids[0] if ids else "builtin"

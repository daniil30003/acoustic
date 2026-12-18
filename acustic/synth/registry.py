# -*- coding: utf-8 -*-
"""Реестр движков: только pyroom, gpurir, custom."""

from . import engines as _engines_mod

_CACHE = None


def engines_list():
    global _CACHE
    if _CACHE is None:
        _CACHE = _engines_mod.make_engines()
    return _CACHE


def engines():
    return engines_list()


def get(engine_id):
    for engine in engines_list():
        if engine.id == engine_id:
            return engine
    return None


def first_available():
    for engine in engines_list():
        if engine.available():
            return engine
    return None


def reload():
    global _CACHE
    _CACHE = None
    _engines_mod._DISCOVERED = None
    return engines_list()

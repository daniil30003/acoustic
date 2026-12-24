# -*- coding: utf-8 -*-
"""Шов между приложением и движками.

Адаптер в simulators/ объявляет ENGINE_ID, ENGINE_TITLE, CONTRACT_VERSION,
PARAMS и create(). Приложение не знает имён классов внутри движка, поэтому
переименования в ядре его не ломают.
"""

import numpy as np

CONTRACT_VERSION = 1


def read_declaration(module):
    engine_id = str(getattr(module, "ENGINE_ID", "") or "")
    create = getattr(module, "create", None)
    if not engine_id or not callable(create):
        return None
    return {
        "id": engine_id,
        "title": str(getattr(module, "ENGINE_TITLE", engine_id)),
        "params": list(getattr(module, "PARAMS", []) or []),
        "create": create,
        "version": int(getattr(module, "CONTRACT_VERSION", 0) or 0),
        "import_error": str(getattr(module, "IMPORT_ERROR", "") or ""),
    }


def split_params(schema, values):
    """Разводит значения по адресатам: конструктор симулятора или simulate()."""
    create, simulate = {}, {}
    for item in schema:
        key = item.get("key")
        if key is None or key not in values:
            continue
        target = create if item.get("target") == "create" else simulate
        target[key] = values[key]
    return create, simulate


def defaults(schema):
    return {item["key"]: item.get("default") for item in schema if "key" in item}


def normalize_step(step):
    arr = np.asarray(step, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr[None, :]
    return arr

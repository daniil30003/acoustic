"""Предподсчитанная таблица путей -> плоские массивы + бинарный поиск."""
from typing import Dict, Tuple
import numpy as np


def _find_mapping(table):
    if isinstance(table, dict): return table
    for n in ("paths", "table", "_table", "data", "_data", "pairs", "_pairs", "map", "_map", "store", "_store"):
        o = getattr(table, n, None)
        if isinstance(o, dict) and len(o): return o
    if hasattr(table, "__dict__"):
        for v in vars(table).values():
            if isinstance(v, dict) and len(v): return v
    raise TypeError("Не найден словарь путей")


def _pair(p):
    if isinstance(p, (tuple, list)) and len(p) >= 2: return float(p[0]), float(p[1])
    d = e = None
    for n in ("distance", "dist", "length", "path_length"):
        if hasattr(p, n): d = float(getattr(p, n)); break
    for n in ("energy", "e", "amplitude"):
        if hasattr(p, n): e = float(getattr(p, n)); break
    if d is None or e is None: raise TypeError(f"Не распознан путь {p!r}")
    return d, e


class PathTable:
    def __init__(self, table, P: int):
        m = _find_mapping(table)
        kab, kba, st, cn, ds, es = [], [], [], [], [], []
        for key, paths in m.items():
            if not paths: continue
            a, b = int(key[0]), int(key[1]); s = len(ds)
            for p in paths:
                d, e = _pair(p); ds.append(d); es.append(e)
            kab.append(a * P + b); kba.append(b * P + a)
            st.append(s); cn.append(len(ds) - s)
        self.P = P
        self.dist = np.asarray(ds); self.energy = np.asarray(es)
        st = np.asarray(st, np.int64); cn = np.asarray(cn, np.int64)
        self.num_pairs = int(st.size); self.num_paths = int(self.dist.size)
        self._orders: Dict[str, Tuple] = {}
        for name, keys in (("ab", np.asarray(kab, np.int64)), ("ba", np.asarray(kba, np.int64))):
            o = np.argsort(keys, kind="stable")
            self._orders[name] = (keys[o], st[o], cn[o])

    def view(self, order): return self._orders[order]
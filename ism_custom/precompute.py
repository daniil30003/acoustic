"""Предподсчёт: Room + таблица путей, один раз на микрофон. Векторизованный numpy + кэш."""
import time
import hashlib
import os
from pathlib import Path
import numpy as np
from .config import adaptive_params
from .geometry import RoomGeometry
from .table import PathTable

CACHE_VERSION = 3


def _ism_cache_dir():
    env = os.environ.get("ISM_CACHE_DIR")
    return Path(env) if env else Path.home() / ".ism_custom_cache"


def _ism_cache_key(room, mic, thr):
    absarr = np.array([p.absorption for p in room.patches], dtype=np.float64)
    h = hashlib.sha1()
    h.update(repr((float(room.size_x), float(room.size_y), float(room.size_z),
                   float(room.patch_size), float(thr), CACHE_VERSION)).encode("utf-8"))
    h.update(absarr.tobytes())
    h.update(np.asarray(mic, dtype=np.float64).tobytes())
    return h.hexdigest()


def _ism_cache_path(key):
    return _ism_cache_dir() / (key + ".npz")


def _ism_cache_write(key, raw):
    d = raw._table if hasattr(raw, "_table") else raw
    items = list(d.items())
    keys = np.array([k for k, _ in items], dtype=np.int64).reshape(-1, 2)
    counts = np.array([len(v) for _, v in items], dtype=np.int64)
    dist = []; energy = []
    for _, v in items:
        for p in v:
            if isinstance(p, (tuple, list)):
                dist.append(float(p[0])); energy.append(float(p[1]))
            else:
                dist.append(float(p.distance)); energy.append(float(p.energy))
    p = _ism_cache_path(key)
    p.parent.mkdir(parents=True, exist_ok=True)
    np.savez(str(p), keys=keys, counts=counts,
             dist=np.array(dist, dtype=np.float64), energy=np.array(energy, dtype=np.float64))


def _ism_cache_save(key, raw):
    try:
        _ism_cache_write(key, raw)
    except Exception:
        pass


def _ism_cache_read(key):
    p = _ism_cache_path(key)
    z = np.load(str(p))
    keys = z["keys"]; counts = z["counts"]; dist = z["dist"]; energy = z["energy"]
    d = {}; off = 0
    for (a, b), c in zip(keys, counts):
        c = int(c)
        d[(int(a), int(b))] = list(zip(dist[off:off + c].tolist(), energy[off:off + c].tolist()))
        off += c
    return d


def _ism_cache_load(key):
    p = _ism_cache_path(key)
    if not p.is_file():
        return None
    try:
        return _ism_cache_read(key)
    except Exception:
        return None


def apply_perwall(room, abs6):
    d = np.array([room.size_x, room.size_y, room.size_z]); tol = 1e-7 * d.max()
    for i in range(room.get_total_patches()):
        c = room.get_patch_center(i); c = np.array([c.x, c.y, c.z])
        on = (np.abs(c) <= tol) | (np.abs(c - d) <= tol)
        ax = int(np.argmax(on)); side = int((np.abs(c - d) <= tol)[ax])
        room.patches[i].absorption = float(abs6[2 * ax + side])


def build_room(dims, absorption, patch_size=None, abs6=None):
    from scene.room import Room
    ps, _ = adaptive_params(dims, absorption)
    room = Room(size_x=dims[0], size_y=dims[1], size_z=dims[2],
                patch_size=float(patch_size or ps), absorption=float(absorption))
    if abs6 is not None: apply_perwall(room, abs6)
    return room


def _table_for_mic(room, mic, thr):
    from precomputation.precomputer_numpy import precompute_numpy
    P = room.get_total_patches()
    key = _ism_cache_key(room, mic, thr)
    raw = _ism_cache_load(key)
    if raw is None:
        t0 = time.perf_counter()
        raw = precompute_numpy(room, mic, energy_threshold=thr)
        dt = time.perf_counter() - t0
        _ism_cache_save(key, raw)
    else:
        dt = 0.0
    return PathTable(raw, P), dt


def build_table(room, mic, energy_threshold=None, absorption=None):
    thr = energy_threshold
    if thr is None:
        from .config import adaptive_energy_threshold
        thr = adaptive_energy_threshold(absorption if absorption is not None else 0.1)
    tbl, dt = _table_for_mic(room, mic, thr)
    geom = RoomGeometry(room)
    return geom, tbl, dt

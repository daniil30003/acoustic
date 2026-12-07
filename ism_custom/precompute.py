"""Предподсчёт: Room + ray-tracing таблица (проектный Precomputer), один раз на микрофон."""
import time
import numpy as np
from .config import adaptive_params
from .geometry import RoomGeometry
from .table import PathTable


def apply_perwall(room, abs6):
    """Опционально: по-стенное поглощение [x0,x1,y0,y1,пол,потолок]."""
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


def build_table(room, mic, energy_threshold=None, absorption=None):
    from precomputation.precomputer import Precomputer
    from core.types import Vector3
    thr = energy_threshold
    if thr is None:
        from .config import adaptive_energy_threshold
        thr = adaptive_energy_threshold(absorption if absorption is not None else 0.1)
    t0 = time.perf_counter()
    raw = Precomputer(room, Vector3(*[float(v) for v in mic]), energy_threshold=thr).precompute()
    dt = time.perf_counter() - t0
    geom = RoomGeometry(room)
    return geom, PathTable(raw, geom.P), dt
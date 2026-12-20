"""Обёртка под интерфейс проекта: предподсчёт на микрофон + ускоренный онлайн (fused)."""
import numpy as np
from .config import TracingConfig, adaptive_params
from .precompute import build_room, _table_for_mic
from .geometry import RoomGeometry
from .online import Tracer
from .fused import simulate_fused


def _mic_list(arr):
    P = np.asarray(arr.positions, float); n = int(getattr(arr, "num_mics", P.shape[0]))
    return [P[i] for i in range(n)] if P.shape[0] == n else [P[:, i] for i in range(n)]


class ISMSimulator:
    def __init__(self, room_config, mic_array, *, config: TracingConfig = None,
                 patch_size=None, energy_threshold=None, abs6=None):
        self.cfg = config or TracingConfig()
        dims = tuple(float(v) for v in room_config.dimensions)
        a = float(room_config.absorption)
        ps, thr = adaptive_params(dims, a)
        self.patch_size = float(patch_size or ps)
        self.energy_threshold = float(energy_threshold or thr)
        self.room = build_room(dims, a, self.patch_size, abs6)
        self.geom = RoomGeometry(self.room)
        self.tracers = []; self.precompute_time = 0.0
        for m in _mic_list(mic_array):
            tbl, dt = _table_for_mic(self.room, m, self.energy_threshold)
            self.precompute_time += dt
            self.tracers.append(Tracer(self.geom, tbl, m, self.cfg))

    def simulate(self, trajectory, **kw):
        pos = np.asarray(trajectory.positions, float).reshape(-1, 3)
        fs = int(trajectory.sample_rate)
        dur = float(kw.get("tmax") or trajectory.step_duration * pos.shape[0])
        return simulate_fused(self.tracers, pos, fs, dur)

    def get_name(self):
        return "ism_custom"

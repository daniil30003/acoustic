"""Обёртка под интерфейс проекта: предподсчёт на микрофон + ускоренный онлайн."""
import numpy as np
from .config import TracingConfig, adaptive_params
from .precompute import build_room, build_table
from .online import Tracer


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
        self.tracers = []; self.precompute_time = 0.0
        for m in _mic_list(mic_array):
            geom, tbl, dt = build_table(self.room, m, self.energy_threshold, a)
            self.precompute_time += dt
            self.tracers.append(Tracer(geom, tbl, m, self.cfg))

    def simulate(self, trajectory, **kw):
        pos = np.asarray(trajectory.positions, float).reshape(-1, 3)
        fs = int(trajectory.sample_rate)
        dur = float(kw.get("tmax") or trajectory.step_duration * pos.shape[0])
        per = [t.rirs(pos, fs, dur) for t in self.tracers]
        return [np.stack([p[k] for p in per], 0) for k in range(pos.shape[0])]

    def get_name(self): return "ism_custom"
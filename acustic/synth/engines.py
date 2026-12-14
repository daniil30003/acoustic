# -*- coding: utf-8 -*-
"""
Три движка комнаты: pyroom, gpurir, custom.

Движки — симуляторы пользователя из папки simulators/ (интерфейс AcousticSimulator:
simulate(trajectory, max_order, **kwargs) -> список RIR формы (num_mics, num_samples)
на каждый шаг траектории). Адаптер находит классы по именам, строит
RoomConfig / MicrophoneArray / SourceTrajectory из данных сцены и приводит
результат к контракту ir() -> список IR по микрофонам.
"""

import importlib.util
import sys
from pathlib import Path

import numpy as np

from ..sampling.space import absorption_from_reflect

REPO_ROOT = Path(__file__).resolve().parent.parent.parent

CLASS_HINTS = (
    ("custom", ("customraytracing", "raytracing", "custom")),
    ("gpurir", ("gpurir", "gpu")),
    ("pyroom", ("pyroomacoustics", "pyroom", "pra")),
)

_DISCOVERED = None


def _ensure_root_on_path():
    root = str(REPO_ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)


def _discover():
    """{engine_id: (cls, file)} и {file: error}."""
    _ensure_root_on_path()
    found, errors = {}, {}
    sim_dir = REPO_ROOT / "simulators"
    if not sim_dir.is_dir():
        return found, {"simulators/": "папка не найдена: " + str(sim_dir)}
    for path in sorted(sim_dir.glob("*.py")):
        if path.name.startswith("__"):
            continue
        mod_name = "acustic_simulators_" + path.stem
        try:
            spec = importlib.util.spec_from_file_location(mod_name, path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = module
            spec.loader.exec_module(module)
        except Exception as exc:
            errors[path.name] = "{}: {}".format(type(exc).__name__, exc)
            continue
        for name, obj in vars(module).items():
            if not isinstance(obj, type):
                continue
            if not (hasattr(obj, "simulate") and hasattr(obj, "get_name")):
                continue
            if obj.__module__ != mod_name:
                continue
            low = name.lower()
            for engine_id, hints in CLASS_HINTS:
                if engine_id in found:
                    continue
                if any(h in low for h in hints):
                    found[engine_id] = (obj, path.name)
                    break
    return found, errors


def discovered():
    global _DISCOVERED
    if _DISCOVERED is None:
        _DISCOVERED = _discover()
    return _DISCOVERED


def _pad(irs):
    length = max(len(ir) for ir in irs) if irs else 1
    out = []
    for ir in irs:
        arr = np.asarray(ir, dtype=np.float32)
        if len(arr) < length:
            arr = np.concatenate([arr, np.zeros(length - len(arr), dtype=np.float32)])
        out.append(arr)
    return out


class _SimulatorEngine:
    id = ""
    title = ""

    def __init__(self, engine_id, title):
        self.id = engine_id
        self.title = title
        self.reason = ""
        self._cls = None
        self._source = ""
        self._core = None
        self._cache = {}
        found, errors = discovered()
        entry = found.get(engine_id)
        if entry is None:
            detail = "; ".join("{}: {}".format(k, v) for k, v in sorted(errors.items()))
            self.reason = "класс не найден в simulators/{}".format(
                ("; ошибки импорта: " + detail) if detail else "")
            return
        self._cls, self._source = entry
        try:
            _ensure_root_on_path()
            from core.acoustic_simulator import RoomConfig, MicrophoneArray, SourceTrajectory
            self._core = (RoomConfig, MicrophoneArray, SourceTrajectory)
        except Exception as exc:
            self.reason = "core.acoustic_simulator не импортируется: {}".format(exc)

    def describe(self):
        return "{}: {}".format(self.id, self.title)

    def available(self):
        return not self.reason and self._cls is not None

    # ---------- построение объектов симулятора ----------

    def _room_config(self, RoomConfig, dims, alpha):
        try:
            return RoomConfig(dimensions=list(dims), absorption=float(alpha))
        except TypeError:
            return RoomConfig(list(dims), float(alpha))

    def _mic_array(self, MicrophoneArray, mics):
        positions = np.asarray(mics, dtype=float)
        try:
            return MicrophoneArray(positions)
        except TypeError:
            return MicrophoneArray(positions=positions)

    def _trajectory(self, SourceTrajectory, positions, sample_rate, step_duration):
        positions = np.asarray(positions, dtype=float)
        if positions.ndim == 1:
            positions = positions[None, :]
        sr = int(sample_rate)
        step = float(step_duration)
        variants = (
            lambda: SourceTrajectory(positions=positions, sample_rate=sr, step_duration=step),
            lambda: SourceTrajectory(positions, sr, step),
            lambda: SourceTrajectory(positions=positions, sample_rate=sr,
                                     step_duration=step, num_steps=len(positions)),
        )
        last = None
        for make in variants:
            try:
                return make()
            except TypeError as exc:
                last = exc
        raise RuntimeError("SourceTrajectory: не подошла сигнатура: {}".format(last))

    def _simulator(self, room, mic_positions):
        key = (tuple(round(v, 2) for v in room["dims"]),
               round(float(room.get("reflect", 0.5)), 3),
               tuple(round(c, 3) for c in np.asarray(mic_positions).ravel()))
        if key in self._cache:
            return self._cache[key]
        RoomConfig, MicrophoneArray, _ = self._core
        alpha = absorption_from_reflect(float(room.get("reflect", 0.5)))
        config = self._room_config(RoomConfig, room["dims"], alpha)
        mics = self._mic_array(MicrophoneArray, mic_positions)
        simulator = self._cls(config, mics)
        self._cache[key] = simulator
        return simulator

    # ---------- контракт рендера ----------

    def ir(self, room, source_path, mic_positions, sample_rate, params):
        if not self.available():
            raise RuntimeError(self.reason)
        _, _, SourceTrajectory = self._core
        simulator = self._simulator(room, mic_positions)
        path = [list(p) for p in (source_path or [])] or \
               [[d / 2.0 for d in room["dims"]]]

        kwargs = dict(params or {})
        ir_duration = float(kwargs.pop("rir_duration", 1.0))
        order = int(kwargs.pop("max_order", 10))
        scene_duration = float(kwargs.pop("scene_duration", 0.0) or 0.0)
        kwargs.pop("tail_density", None)
        kwargs.setdefault("rir_duration", ir_duration)
        kwargs.setdefault("tmax", max(1.0, ir_duration * 2.0))
        kwargs.setdefault("tdiff", 0.1)

        steps = len(path)
        if steps > 1 and scene_duration > 0:
            step_duration = scene_duration / float(steps - 1)
        else:
            step_duration = max(ir_duration, 0.1)
        trajectory = self._trajectory(SourceTrajectory, path, sample_rate, step_duration)

        rirs = simulator.simulate(trajectory, max_order=order, **kwargs)
        if not rirs:
            raise RuntimeError("{}: simulate() вернул пустой список".format(self.id))
        step = np.asarray(rirs[len(rirs) // 2], dtype=np.float32)
        if step.ndim == 1:
            step = step[None, :]
        return _pad([step[m] for m in range(step.shape[0])])


def make_engines():
    return [
        _SimulatorEngine("pyroom", "pyroomacoustics, метод изображений (CPU)"),
        _SimulatorEngine("gpurir", "gpuRIR, гибрид ISM + диффузный хвост (GPU)"),
        _SimulatorEngine("custom", "твоя трассировка лучей: предподсчёт + онлайн"),
    ]

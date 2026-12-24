# -*- coding: utf-8 -*-
"""Реестр движков комнаты через объявление адаптера, а не имена классов."""

import importlib.util
import sys
from pathlib import Path

import numpy as np

from ..sampling.space import absorption_from_reflect
from .contract import CONTRACT_VERSION, read_declaration, split_params, defaults, normalize_step

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
PREFERRED = ("pyroom", "gpurir", "ism_custom", "ism_custom_gpu")
_DISCOVERED = None


def _ensure_root_on_path():
    root = str(REPO_ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)


def _discover():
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
        decl = read_declaration(module)
        if decl is None:
            errors[path.name] = "нет ENGINE_ID / create()"
            continue
        decl["file"] = path.name
        found[decl["id"]] = decl
    return found, errors


def discovered():
    global _DISCOVERED
    if _DISCOVERED is None:
        _DISCOVERED = _discover()
    return _DISCOVERED


def engine_ids():
    found, _ = discovered()
    ordered = [i for i in PREFERRED if i in found]
    ordered += sorted(i for i in found if i not in PREFERRED)
    return ordered


def _pad(irs, length=None):
    target = int(length) if length is not None else (max(len(ir) for ir in irs) if irs else 1)
    target = max(1, target)
    out = []
    for ir in irs:
        arr = np.asarray(ir, dtype=np.float32).ravel()
        if len(arr) < target:
            arr = np.concatenate([arr, np.zeros(target - len(arr), dtype=np.float32)])
        elif len(arr) > target:
            arr = arr[:target]
        out.append(np.ascontiguousarray(arr, dtype=np.float32))
    return out


class _SimulatorEngine:
    def __init__(self, engine_id, spec=None, errors=None):
        self.id = engine_id
        self._spec = spec
        self.title = (spec or {}).get("title", engine_id)
        self.reason = ""
        self._core = None
        self._cache = {}
        if spec is None:
            detail = "; ".join("{}: {}".format(k, v) for k, v in sorted((errors or {}).items()))
            self.reason = "адаптер не найден в simulators/"
            if detail:
                self.reason += "; ошибки импорта: " + detail
            return
        import_error = str(spec.get("import_error", "") or "").strip()
        if import_error:
            self.reason = "нет зависимости: " + import_error
        if int(spec.get("version", 0)) != CONTRACT_VERSION:
            self.reason = "версия контракта {} (приложение ждёт {})".format(
                spec.get("version"), CONTRACT_VERSION)
            return
        try:
            _ensure_root_on_path()
            from core.acoustic_simulator import RoomConfig, MicrophoneArray, SourceTrajectory
            self._core = (RoomConfig, MicrophoneArray, SourceTrajectory)
        except Exception as exc:
            if not self.reason:
                self.reason = "core.acoustic_simulator не импортируется: {}".format(exc)

    def describe(self):
        title = str(self.title or "")
        if title.startswith(self.id + ":"):
            return title
        return "{}: {}".format(self.id, self.title)

    def available(self):
        return not self.reason and self._spec is not None

    def params_schema(self):
        return list((self._spec or {}).get("params", []))

    def default_params(self):
        return defaults(self.params_schema())

    def _room_config(self, cls, dims, alpha):
        try:
            return cls(dimensions=list(dims), absorption=float(alpha))
        except TypeError:
            return cls(list(dims), float(alpha))

    def _mic_array(self, cls, mics):
        positions = np.asarray(mics, dtype=float)
        try:
            return cls(positions)
        except TypeError:
            return cls(positions=positions)

    def _trajectory(self, cls, positions, sample_rate, step_duration):
        positions = np.asarray(positions, dtype=float)
        if positions.ndim == 1:
            positions = positions[None, :]
        sr, step = int(sample_rate), float(step_duration)
        variants = (
            lambda: cls(positions=positions, sample_rate=sr, step_duration=step),
            lambda: cls(positions, sr, step),
        )
        last = None
        for make in variants:
            try:
                return make()
            except TypeError as exc:
                last = exc
        raise RuntimeError("SourceTrajectory: не подошла сигнатура: {}".format(last))

    def _simulator(self, room, mic_positions, create_params):
        abs6 = [round(float(v), 6) for v in (room.get("abs6") or [])]
        key = (tuple(round(v, 2) for v in room["dims"]),
               round(float(room.get("reflect", 0.5)), 3),
               tuple(abs6),
               tuple(round(c, 3) for c in np.asarray(mic_positions).ravel()),
               tuple(sorted((k, round(float(v), 6)) for k, v in create_params.items()
                            if isinstance(v, (int, float)))))
        if key in self._cache:
            return self._cache[key]
        RoomConfig, MicrophoneArray, _ = self._core
        alpha = (sum(abs6) / len(abs6)) if abs6 else absorption_from_reflect(
            float(room.get("reflect", 0.5)))
        config = self._room_config(RoomConfig, room["dims"], alpha)
        mics = self._mic_array(MicrophoneArray, mic_positions)
        params = dict(create_params)
        if len(abs6) == 6:
            params["abs6"] = abs6
        simulator = self._spec["create"](config, mics, params)
        self._cache[key] = simulator
        return simulator

    def ir(self, room, source_path, mic_positions, sample_rate, params):
        if not self.available():
            raise RuntimeError(self.reason)
        _, _, SourceTrajectory = self._core
        values = dict(params or {})
        ir_duration = float(values.pop("rir_duration", 1.0))
        order = int(values.pop("max_order", 10))
        scene_duration = float(values.pop("scene_duration", 0.0) or 0.0)
        values.pop("tail_density", None)
        create_params, sim_params = split_params(self.params_schema(), values)
        order = int(sim_params.pop("max_order", order))
        sim_params.setdefault("rir_duration", ir_duration)
        # Длина IR — ровно запрошенная пользователем (не удваиваем и не min 1 с).
        sim_params.setdefault("tmax", max(0.05, ir_duration))
        sim_params.setdefault("tdiff", 0.1)

        simulator = self._simulator(room, mic_positions, create_params)
        path = [list(p) for p in (source_path or [])] or [[d / 2.0 for d in room["dims"]]]
        steps = len(path)
        step_duration = (scene_duration / float(steps - 1)
                         if steps > 1 and scene_duration > 0 else max(ir_duration, 0.05))
        trajectory = self._trajectory(SourceTrajectory, path, sample_rate, step_duration)
        rirs = simulator.simulate(trajectory, max_order=order, **sim_params)
        if not rirs:
            raise RuntimeError("{}: simulate() вернул пустой список".format(self.id))
        step = normalize_step(rirs[len(rirs) // 2])
        target = max(1, int(round(float(sample_rate) * max(0.05, ir_duration))))
        return _pad([step[m] for m in range(step.shape[0])], target)


def make_engines():
    found, errors = discovered()
    return [_SimulatorEngine(ident, found.get(ident), errors) for ident in engine_ids()]

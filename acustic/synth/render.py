# -*- coding: utf-8 -*-
"""
Рендер сцены через единый контракт движка: engine.ir(...) -> список IR по микрофонам.

Шум задаётся относительно сигнала: уровень берётся из SNR сцены и генерируется
отдельно на каждый канал. Разметка сцен экспортируется покадрово — строка на
шаг времени на каждый источник, включая неподвижные.
"""

import csv
import json
import math
from pathlib import Path

import numpy as np

from ..audio.wavio import read_wav

MIC_OFFSETS = [
    [1.0, 1.0, 1.0], [-1.0, -1.0, 1.0], [-1.0, 1.0, -1.0], [1.0, -1.0, -1.0],
]
DEFAULT_TIME_STEP = 0.05
EVENT_COLUMNS = ["time_step", "t", "class", "representative", "active",
                 "azimuth", "elevation", "distance", "x", "y", "z"]


def renders_dir(controller):
    path = Path(controller.folder) / "exports" / "renders"
    path.mkdir(parents=True, exist_ok=True)
    return path


def mic_positions(center, radius):
    norm = np.sqrt(3.0)
    return [[center[i] + off[i] * radius / norm for i in range(3)] for off in MIC_OFFSETS]


def _convolve(signal, ir):
    n = len(signal) + len(ir) - 1
    size = 1
    while size < n:
        size *= 2
    spec = np.fft.rfft(signal, size) * np.fft.rfft(ir, size)
    return np.fft.irfft(spec, size)[:n]


def _db(value):
    return 10.0 ** (float(value) / 20.0)


def _resample(clip, source_rate, target_rate, length):
    if clip.size == 0:
        return np.zeros(length, dtype=np.float32)
    if source_rate == target_rate:
        if clip.size >= length:
            return clip[:length].astype(np.float32)
        return np.pad(clip, (0, length - clip.size)).astype(np.float32)
    factor = source_rate / float(target_rate)
    positions = np.arange(length) * factor
    return np.interp(positions, np.arange(clip.size), clip).astype(np.float32)


def _path_positions(path, segments):
    path = [list(p) for p in path]
    if len(path) <= 1 or segments <= 1:
        return [path[len(path) // 2]]
    pts = np.asarray(path, dtype=float)
    seg_len = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    total = float(seg_len.sum())
    if total <= 1e-9:
        return [path[0]]
    cum = np.concatenate([[0.0], np.cumsum(seg_len)])
    out = []
    for i in range(segments):
        t = total * (i + 0.5) / segments
        j = min(max(int(np.searchsorted(cum, t, side="right") - 1), 0), len(seg_len) - 1)
        frac = (t - cum[j]) / max(seg_len[j], 1e-9)
        out.append((pts[j] + (pts[j + 1] - pts[j]) * frac).tolist())
    return out


def position_at(path, t, duration):
    """Позиция источника на момент t: линейно вдоль ломаной траектории."""
    pts = [list(p) for p in (path or [])]
    if not pts:
        return [0.0, 0.0, 0.0]
    if len(pts) == 1 or duration <= 0:
        return [float(v) for v in pts[0]]
    u = max(0.0, min(1.0, float(t) / float(duration))) * (len(pts) - 1)
    i = min(int(u), len(pts) - 2)
    f = u - i
    return [pts[i][k] + (pts[i + 1][k] - pts[i][k]) * f for k in range(3)]


def frame_times(duration, time_step=None):
    step = max(0.005, float(time_step or DEFAULT_TIME_STEP))
    count = max(1, int(math.ceil(float(duration) / step)))
    return [round(i * step, 6) for i in range(count)], step


def doa_of(position, center):
    dx, dy, dz = [float(position[k]) - float(center[k]) for k in range(3)]
    dist = math.sqrt(dx * dx + dy * dy + dz * dz)
    if dist <= 1e-9:
        return 0.0, 0.0, 0.0
    az = math.degrees(math.atan2(dy, dx)) % 360.0
    el = math.degrees(math.asin(max(-1.0, min(1.0, dz / dist))))
    return az, el, dist


class SceneRenderer:
    def __init__(self, controller, engine, cfg):
        self.controller = controller
        self.engine = engine
        self.cfg = dict(cfg)

    def render(self, scene):
        sr = int(self.cfg.get("sample_rate", 16000))
        params = dict(self.cfg.get("engine_params") or {})
        params.setdefault("rir_duration", float(self.cfg.get("ir_duration", 1.0)))
        segments = max(1, int(self.cfg.get("motion_segments", 1)))
        radius = float(self.cfg.get("mic_radius", 0.05))
        duration = float(scene.get("duration", 6.0))
        total = int(duration * sr)
        channels = [np.zeros(total, dtype=np.float64) for _ in MIC_OFFSETS]
        active = np.zeros(total, dtype=bool)

        room = scene.get("room", {})
        dims = room.get("dims", [0.0, 0.0, 0.0])
        center = [float(dims[k]) / 2.0 for k in range(3)]
        mics = mic_positions(center, radius)

        for source in scene.get("sources", []):
            rec = self.controller.project.find_recording(source.get("recording_id", ""))
            if rec is None:
                continue
            audio = read_wav(self.controller.resolve_recording_path(rec))
            a = int(float(source.get("clip_onset", source.get("onset", 0.0))) * audio.sample_rate)
            length = int((float(source["offset"]) - float(source["onset"])) * sr)
            if length <= 0:
                continue
            clip = audio.data[a:a + int(np.ceil(length * audio.sample_rate / float(sr)))]
            if clip.size == 0:
                continue
            clip = _resample(clip, audio.sample_rate, sr, length)
            clip = clip * _db(float(source.get("gain_db", 0.0)))

            call_params = dict(params)
            call_params.setdefault("scene_duration", duration)
            path = source.get("path") or [source.get("position", center)]
            positions = _path_positions(path, segments)
            start = int(float(source["onset"]) * sr)
            stop = min(total, int(float(source["offset"]) * sr))
            if stop > start:
                active[start:stop] = True
            n_steps = len(positions)
            for step_index, pos in enumerate(positions):
                step_start = start + length * step_index // n_steps
                step_end = start + length * (step_index + 1) // n_steps
                dry = clip[step_start - start: step_end - start]
                if dry.size == 0:
                    continue
                irs = self.engine.ir(room, [pos], mics, sr, call_params)
                for ch, ir in zip(channels, irs):
                    wet = _convolve(dry, ir)
                    end = min(total, step_start + len(wet))
                    if end > step_start:
                        ch[step_start:end] += wet[: end - step_start]

        peak = max(float(np.max(np.abs(ch))) for ch in channels) or 1.0
        gain = _db(float(self.cfg.get("gain_db", -3.0))) / max(1.0, peak)
        snr = float(scene.get("snr", self.cfg.get("snr_db", 20.0)))
        rms = 0.0
        if active.any():
            joined = np.concatenate([ch[active] for ch in channels])
            if joined.size:
                rms = float(np.sqrt(np.mean(joined * joined)))
        noise_amp = rms / (10.0 ** (snr / 20.0)) if rms > 0 else 0.0
        rng = np.random.RandomState(int(scene.get("seed", 0)))
        out = []
        for ch in channels:
            noise = rng.standard_normal(total) * noise_amp
            out.append(np.clip((ch + noise) * gain, -1.0, 1.0).astype(np.float32))
        return {"channels": out, "sample_rate": sr, "snr_db": snr}


def write_events_csv(path, scene, time_step=None, sample_rate=None, class_names=None):
    """Покадровая разметка: строка на шаг времени на каждый источник."""
    duration = float(scene.get("duration", 0.0))
    times, step = frame_times(duration, scene.get("time_step") or time_step)
    room = scene.get("room", {})
    dims = room.get("dims", [0.0, 0.0, 0.0])
    center = [float(dims[k]) / 2.0 for k in range(3)]
    sources = scene.get("sources", [])
    names = class_names or {}
    with open(str(path), "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(EVENT_COLUMNS)
        for t in times:
            for index, source in enumerate(sources):
                path_pts = source.get("path") or [source.get("position", center)]
                pos = position_at(path_pts, t, duration)
                az, el, dist = doa_of(pos, center)
                onset = float(source.get("onset", 0.0))
                offset = float(source.get("offset", 0.0))
                rid = source.get("representative_id", "")
                writer.writerow([
                    "{:.3f}".format(step), "{:.3f}".format(t),
                    names.get(rid, source.get("class_name", rid)),
                    index,
                    1 if onset <= t < offset else 0,
                    "{:.2f}".format(az), "{:.2f}".format(el), "{:.3f}".format(dist),
                    "{:.3f}".format(pos[0]), "{:.3f}".format(pos[1]), "{:.3f}".format(pos[2]),
                ])
    return path


def write_manifest(path, scene, cfg, engine_id, files, sample_rate, class_names=None):
    duration = float(scene.get("duration", 0.0))
    _times, step = frame_times(duration, scene.get("time_step") or cfg.get("time_step"))
    room = scene.get("room", {})
    dims = room.get("dims", [0.0, 0.0, 0.0])
    center = [float(dims[k]) / 2.0 for k in range(3)]
    radius = float(cfg.get("mic_radius", 0.05))
    names = class_names or {}
    sources = []
    for index, source in enumerate(scene.get("sources", [])):
        item = dict(source)
        item["representative"] = index
        item["class_name"] = names.get(source.get("representative_id", ""),
                                       source.get("representative_id", ""))
        sources.append(item)
    data = {
        "scene_id": scene.get("id", ""),
        "engine": engine_id,
        "sample_rate": sample_rate,
        "duration": duration,
        "time_step": step,
        "snr_db": scene.get("snr", ""),
        "event_columns": EVENT_COLUMNS,
        "config": cfg,
        "room": room,
        "microphones": {
            "layout": "tetrahedron",
            "radius": radius,
            "center": center,
            "positions": mic_positions(center, radius),
            "channel_order": [0, 1, 2, 3],
            "units": "m",
        },
        "sources": sources,
        "files": {key: str(value) for key, value in (files or {}).items()},
    }
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

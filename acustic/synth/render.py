# -*- coding: utf-8 -*-
"""
Рендер сцены через контракт движка: engine.ir(...) -> список IR по микрофонам.

Шум задаётся относительно сигнала по SNR сцены, отдельно на каждый канал.
Выход: renders/<engine>/sc_XXXX.wav (+_mic1.wav) и покадровый sc_XXXX.csv.
Метаданные всего набора: exports/scenes.csv и exports/dataset.json.
"""

import csv
import json
import math
import wave
from datetime import datetime
from pathlib import Path

import numpy as np

from ..audio.wavio import read_wav
from .arrays import FORWARD, place_array

MIC_OFFSETS = [
    [1.0, 1.0, 1.0], [-1.0, -1.0, 1.0], [-1.0, 1.0, -1.0], [1.0, -1.0, -1.0],
]
DEFAULT_TIME_STEP = 0.05
EVENT_COLUMNS = ["t", "class", "representative", "active",
                 "azimuth", "elevation", "distance", "x", "y", "z"]
SCENE_COLUMNS = ["scene_id", "engine", "split", "scenario",
                 "room_x", "room_y", "room_z",
                 "abs_x0", "abs_x1", "abs_y0", "abs_y1", "abs_floor", "abs_ceiling",
                 "t60", "motion", "held_out", "snr_db", "seed",
                 "duration_s", "sample_rate", "sources", "mic_radius", "file"]


def renders_dir(controller, engine_id=None):
    path = Path(controller.folder) / "exports" / "renders"
    if engine_id:
        path = path / str(engine_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def exports_dir(controller):
    path = Path(controller.folder) / "exports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def mic_positions(center, radius):
    norm = np.sqrt(3.0)
    return [[center[i] + off[i] * radius / norm for i in range(3)] for off in MIC_OFFSETS]


def array_setup(scene, cfg):
    """Массив и точка привязки для сцены; без массива — тетраэдр по радиусу."""
    room = scene.get("room", {})
    dims = room.get("dims", [0.0, 0.0, 0.0])
    center = [float(dims[k]) / 2.0 for k in range(3)]
    spec = cfg.get("mic_array") or {}
    positions = spec.get("positions")
    if not positions:
        radius = float(cfg.get("mic_radius", 0.05))
        return mic_positions(center, radius), center, None
    anchor = [float(v) for v in (spec.get("anchor") or center)]
    direction = spec.get("direction") or list(FORWARD)
    scale = float(spec.get("scale", 1.0))
    return place_array(positions, anchor, direction, scale), anchor, spec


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
        duration = float(scene.get("duration", 6.0))
        total = int(duration * sr)
        channels = [np.zeros(total, dtype=np.float64) for _ in MIC_OFFSETS]
        active = np.zeros(total, dtype=bool)

        room = scene.get("room", {})
        dims = room.get("dims", [0.0, 0.0, 0.0])
        center = [float(dims[k]) / 2.0 for k in range(3)]
        mics, _anchor, _spec = array_setup(scene, self.cfg)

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


def write_events_csv(path, scene, time_step=None, sample_rate=None,
                     class_names=None, anchor=None):
    """Покадровая разметка: строка на шаг времени на каждый источник."""
    duration = float(scene.get("duration", 0.0))
    times, _step = frame_times(duration, scene.get("time_step") or time_step)
    room = scene.get("room", {})
    dims = room.get("dims", [0.0, 0.0, 0.0])
    center = [float(v) for v in (anchor or [float(dims[k]) / 2.0 for k in range(3)])]
    names = class_names or {}
    with open(str(path), "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(EVENT_COLUMNS)
        for t in times:
            for index, source in enumerate(scene.get("sources", [])):
                pts = source.get("path") or [source.get("position", center)]
                pos = position_at(pts, t, duration)
                az, el, dist = doa_of(pos, center)
                onset = float(source.get("onset", 0.0))
                offset = float(source.get("offset", 0.0))
                rid = source.get("representative_id", "")
                writer.writerow([
                    "{:.3f}".format(t),
                    names.get(rid, source.get("class_name", rid)),
                    index,
                    1 if onset <= t < offset else 0,
                    "{:.2f}".format(az), "{:.2f}".format(el), "{:.3f}".format(dist),
                    "{:.3f}".format(pos[0]), "{:.3f}".format(pos[1]), "{:.3f}".format(pos[2]),
                ])
    return path


def _wav_info(path):
    try:
        with wave.open(str(path), "rb") as wf:
            rate = wf.getframerate()
            frames = wf.getnframes()
            return int(rate), (frames / float(rate) if rate else 0.0)
    except Exception:
        return 0, 0.0


def scene_row(scene, engine_id, wav_path, mic_radius):
    room = scene.get("room", {})
    dims = list(room.get("dims", [0.0, 0.0, 0.0]))
    abs6 = list(room.get("abs6", [0.0] * 6)) + [0.0] * 6
    rate, duration = _wav_info(wav_path)
    return {
        "scene_id": scene.get("id", ""),
        "engine": engine_id,
        "split": scene.get("split", ""),
        "scenario": "+".join(scene.get("classes", [])),
        "room_x": dims[0], "room_y": dims[1], "room_z": dims[2],
        "abs_x0": abs6[0], "abs_x1": abs6[1], "abs_y0": abs6[2],
        "abs_y1": abs6[3], "abs_floor": abs6[4], "abs_ceiling": abs6[5],
        "t60": room.get("t60", ""),
        "motion": room.get("motion", ""),
        "held_out": int(bool(room.get("held_out"))),
        "snr_db": scene.get("snr", ""),
        "seed": scene.get("seed", ""),
        "duration_s": round(duration, 3),
        "sample_rate": rate,
        "sources": len(scene.get("sources", [])),
        "mic_radius": mic_radius,
        "file": "renders/{}/{}".format(engine_id, Path(wav_path).name),
    }


def rebuild_index(controller, mic_radius=0.05, mic_array=None):
    """Пересобирает exports/scenes.csv и exports/dataset.json по файлам на диске."""
    base = renders_dir(controller)
    scenes = {s["id"]: s for s in (controller.project.plan or {}).get("scenes", [])}
    rows, engines = [], []
    for folder in sorted(p for p in base.iterdir() if p.is_dir()):
        engines.append(folder.name)
        for wav in sorted(folder.glob("*.wav")):
            if wav.name.endswith("_mic1.wav"):
                continue
            scene = scenes.get(wav.stem)
            if scene is None:
                continue
            rows.append(scene_row(scene, folder.name, wav, mic_radius))
    out = exports_dir(controller)
    with (out / "scenes.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=SCENE_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    rates = sorted({r["sample_rate"] for r in rows if r["sample_rate"]})
    data = {
        "generated": datetime.now().isoformat(timespec="seconds"),
        "project": controller.project.name,
        "engines": engines,
        "scenes": len(rows),
        "sample_rates": rates,
        "event_columns": EVENT_COLUMNS,
        "scene_columns": SCENE_COLUMNS,
        "time_base": "секунды от начала файла сцены",
        "units": {"distance": "m", "angles": "deg", "time": "s"},
        "coordinate_system": "правая, X вправо, Y вглубь, Z вверх; начало в углу комнаты",
        "microphones": {
            "name": (mic_array or {}).get("name", "Тетраэдр"),
            "count": len((mic_array or {}).get("positions") or MIC_OFFSETS),
            "radius": float(mic_radius),
            "scale": float((mic_array or {}).get("scale", 1.0)),
            "direction": (mic_array or {}).get("direction", [1.0, 0.0, 0.0]),
            "anchor": (mic_array or {}).get("anchor") or [],
            "channel_order": list(range(len((mic_array or {}).get("positions")
                                            or MIC_OFFSETS))),
            "offsets": (mic_array or {}).get("positions") or MIC_OFFSETS,
            "position_rule": "привязка + поворот(направление) * масштаб * offsets",
        },
        "representative_rule": "индекс источника внутри сцены, с 0",
    }
    (out / "dataset.json").write_text(json.dumps(data, ensure_ascii=False, indent=2),
                                    encoding="utf-8")
    return rows

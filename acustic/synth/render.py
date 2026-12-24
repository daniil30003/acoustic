# -*- coding: utf-8 -*-
"""
Рендер сцены через контракт движка: engine.ir(...) -> список IR по микрофонам.

Массив микрофонов размещается в случайной точке сцены (scene["mic_anchor"]) или
в явно заданной привязке массива. Каждый источник получает собственный SNR
относительно уровня фонового шума. Выход: только WAV и CSV на сцену в
renders/<engine>/<split>/; превью-канал _mic1 не создаётся.
"""

import csv
import json
import math
import wave
from datetime import datetime
from pathlib import Path

import numpy as np

from ..audio.wavio import read_wav
from ..sampling.space import absorption_from_reflect
from .arrays import FORWARD, place_array

MIC_OFFSETS = [
    [1.0, 1.0, 1.0], [-1.0, -1.0, 1.0], [-1.0, 1.0, -1.0], [1.0, -1.0, -1.0],
]
DEFAULT_TIME_STEP = 0.05
BASE_NOISE_RMS = 0.01
EVENT_COLUMNS = ["t", "class", "representative", "snr_db",
                 "azimuth", "elevation", "distance", "x", "y", "z"]
SCENE_COLUMNS = ["scene_id", "engine", "split", "scenario",
                 "room_x", "room_y", "room_z",
                 "abs_x0", "abs_x1", "abs_y0", "abs_y1", "abs_floor", "abs_ceiling",
                 "t60", "motion", "held_out", "snr_db", "seed",
                 "duration_s", "sample_rate", "sources", "mic_radius",
                 "mic_x", "mic_y", "mic_z", "file"]


def renders_dir(controller, engine_id=None, split=None):
    path = Path(controller.folder) / "exports" / "renders"
    if engine_id:
        path = path / str(engine_id)
        if split:
            path = path / str(split)
    path.mkdir(parents=True, exist_ok=True)
    return path


def exports_dir(controller):
    path = Path(controller.folder) / "exports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def mic_positions(center, radius):
    norm = np.sqrt(3.0)
    return [[center[i] + off[i] * radius / norm for i in range(3)] for off in MIC_OFFSETS]


def scene_center(scene):
    room = scene.get("room", {}) if isinstance(scene, dict) else {}
    dims = room.get("dims", [0.0, 0.0, 0.0])
    return [float(dims[k]) / 2.0 for k in range(3)]


def array_setup(scene, cfg):
    """Массив и точка привязки для сцены.

    Приоритет привязки: явный anchor массива → scene["mic_anchor"] (случайная
    точка из плана) → центр комнаты.
    """
    room = scene.get("room", {})
    dims = room.get("dims", [0.0, 0.0, 0.0])
    center = [float(dims[k]) / 2.0 for k in range(3)]
    spec = cfg.get("mic_array") or {}
    positions = spec.get("positions")
    random_anchor = scene.get("mic_anchor") if isinstance(scene, dict) else None
    if not positions:
        radius = float(cfg.get("mic_radius", 0.05))
        anchor = [float(v) for v in random_anchor] if random_anchor else center
        return mic_positions(anchor, radius), anchor, None
    explicit = spec.get("anchor") or []
    anchor = [float(v) for v in (explicit or random_anchor or center)]
    direction = spec.get("direction") or list(FORWARD)
    scale = float(spec.get("scale", 1.0))
    return place_array(positions, anchor, direction, scale), anchor, spec


def _convolve(signal, ir):
    n = len(signal) + len(ir) - 1
    if n <= 0:
        return np.zeros(0, dtype=np.float64)
    size = 1
    while size < n:
        size *= 2
    spec = np.fft.rfft(signal, size) * np.fft.rfft(ir, size)
    return np.fft.irfft(spec, size)[:n]


def _db(value):
    return 10.0 ** (float(value) / 20.0)


def _resample(clip, source_rate, target_rate, length):
    if length <= 0:
        return np.zeros(0, dtype=np.float32)
    if clip.size == 0:
        return np.zeros(length, dtype=np.float32)
    if source_rate == target_rate:
        if clip.size >= length:
            return clip[:length].astype(np.float32)
        return np.pad(clip, (0, length - clip.size)).astype(np.float32)
    # Антиалиасинговый ресемплинг (polyphase FIR). Если scipy недоступен —
    # линейная интерполяция как запасной вариант.
    try:
        from math import gcd
        from scipy.signal import resample_poly
        g = gcd(int(source_rate), int(target_rate))
        up = int(target_rate) // g
        down = int(source_rate) // g
        resampled = resample_poly(clip.astype(np.float64), up, down).astype(np.float32)
        if resampled.size >= length:
            return resampled[:length]
        return np.pad(resampled, (0, length - resampled.size)).astype(np.float32)
    except Exception:
        factor = source_rate / float(target_rate)
        positions = np.arange(length) * factor
        return np.interp(positions, np.arange(clip.size), clip).astype(np.float32)


def _path_positions(path, segments):
    """Совместимость: середины временных отрезков на [0, 1]."""
    path = [list(p) for p in (path or [])]
    if not path:
        return []
    if len(path) == 1 or segments <= 1:
        return [path[0]]
    return [position_at(path, (i + 0.5) / segments, 1.0) for i in range(segments)]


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
        total = max(0, int(round(duration * sr)))
        room = scene.get("room", {})
        dims = room.get("dims", [0.0, 0.0, 0.0])
        mics, anchor, _spec = array_setup(scene, self.cfg)
        num_mics = len(mics)
        channels = [np.zeros(total, dtype=np.float64) for _ in range(num_mics)]
        source_mix = [np.zeros(total, dtype=np.float64) for _ in range(num_mics)]
        noise_rms = float(self.cfg.get("noise_rms", BASE_NOISE_RMS))

        def flush_source():
            rms = 0.0
            if active_indices:
                joined = np.concatenate([source_mix[ch][active_indices] for ch in range(num_mics)])
                if joined.size:
                    rms = float(np.sqrt(np.mean(joined * joined)))
            raw_snr = source.get("snr_db", scene.get("snr", self.cfg.get("snr_db", 20.0)))
            try:
                snr = float(raw_snr)
            except (TypeError, ValueError):
                snr = float(scene.get("snr", 20.0) or 20.0)
            if rms > 0:
                target_rms = noise_rms * (10.0 ** (snr / 20.0))
                scale = target_rms / rms
                for ch in range(num_mics):
                    channels[ch][:] += source_mix[ch] * scale
            for ch in range(num_mics):
                source_mix[ch][:] = 0.0

        for source in scene.get("sources", []):
            rec = self.controller.project.find_recording(source.get("recording_id", ""))
            if rec is None:
                continue
            audio = read_wav(self.controller.resolve_recording_path(rec))
            onset = float(source.get("onset", 0.0))
            offset = min(duration, float(source.get("offset", onset)))
            length = int(round((offset - onset) * sr))
            if length <= 0:
                continue
            a = int(round(float(source.get("clip_onset", source.get("onset", 0.0))) * audio.sample_rate))
            need = int(np.ceil(length * audio.sample_rate / float(sr)))
            clip = audio.data[a:a + need]
            if clip.size == 0:
                continue
            clip = _resample(clip, audio.sample_rate, sr, length)
            clip = clip * _db(float(source.get("gain_db", 0.0)))
            call_params = dict(params)
            call_params.setdefault("scene_duration", duration)
            path = source.get("path") or [source.get("position", anchor)]
            start = int(round(onset * sr))
            active_indices = slice(max(0, start), min(total, start + length))
            n_steps = segments if len(path) > 1 else 1
            for step_index in range(n_steps):
                t0 = onset + (offset - onset) * step_index / float(n_steps)
                t1 = onset + (offset - onset) * (step_index + 1) / float(n_steps)
                pos = position_at(path, 0.5 * (t0 + t1), duration)
                a_idx = int(round((t0 - onset) * sr))
                b_idx = int(round((t1 - onset) * sr))
                dry = clip[a_idx:b_idx]
                if dry.size == 0:
                    continue
                irs = self.engine.ir(room, [pos], mics, sr, call_params)
                irs = list(irs)
                if len(irs) < num_mics:
                    irs += [np.zeros(1, dtype=np.float32)] * (num_mics - len(irs))
                for ch in range(num_mics):
                    wet = _convolve(dry, irs[ch])
                    step_start = start + a_idx
                    end = min(total, step_start + len(wet))
                    if end > step_start:
                        source_mix[ch][step_start:end] += wet[: end - step_start]
            flush_source()

        rng = np.random.RandomState(int(scene.get("seed", 0)))
        random_noise = []
        peak = 1e-12
        for ch in range(num_mics):
            noise = rng.standard_normal(total) * noise_rms
            random_noise.append(noise)
            mixed = channels[ch] + noise
            channels[ch] = mixed
            if mixed.size:
                peak = max(peak, float(np.max(np.abs(mixed))))
        gain = _db(float(self.cfg.get("gain_db", -3.0))) / max(1.0, peak)
        out = [np.clip(ch * gain, -1.0, 1.0).astype(np.float32) for ch in channels]
        snrs = [s.get("snr_db", scene.get("snr")) for s in scene.get("sources", [])
                if s.get("snr_db", scene.get("snr")) is not None]
        return {"channels": out, "sample_rate": sr,
                "snr_db": float(np.mean([float(v) for v in snrs])) if snrs else None}


def write_events_csv(path, scene, time_step=None, sample_rate=None,
                     class_names=None, anchor=None):
    """Покадровая разметка только для звучащих источников.

    Время t отсчитывается от начала синтеза сцены (0). Колонки active нет.
    """
    duration = float(scene.get("duration", 0.0))
    times, _step = frame_times(duration, scene.get("time_step") or time_step)
    room = scene.get("room", {})
    dims = room.get("dims", [0.0, 0.0, 0.0])
    default_center = [float(v) for v in (anchor or scene.get("mic_anchor")
                                         or [float(dims[k]) / 2.0 for k in range(3)])]
    names = class_names or {}
    with open(str(path), "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(EVENT_COLUMNS)
        sources = list(scene.get("sources", []))
        for t in times:
            for index, source in enumerate(sources):
                onset = float(source.get("onset", 0.0))
                offset = float(source.get("offset", 0.0))
                if not (onset <= t < offset):
                    continue
                pts = source.get("path") or [source.get("position", default_center)]
                pos = position_at(pts, t, duration)
                az, el, dist = doa_of(pos, default_center)
                rid = source.get("representative_id", "")
                snr = source.get("snr_db", scene.get("snr", ""))
                writer.writerow([
                    "{:.3f}".format(t),
                    names.get(rid, source.get("class_name", rid)),
                    index,
                    "" if snr is None else "{:.1f}".format(float(snr)),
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


def scene_row(scene, engine_id, wav_path, mic_radius, mic_array=None):
    room = scene.get("room", {})
    dims = list(room.get("dims", [0.0, 0.0, 0.0]))
    raw_abs6 = list(room.get("abs6") or [])
    if len(raw_abs6) != 6:
        alpha = absorption_from_reflect(float(room.get("reflect", 0.5)))
        abs6 = [round(alpha, 4)] * 6
    else:
        abs6 = raw_abs6
    rate, duration = _wav_info(wav_path)
    split = scene.get("split", "")
    name = Path(wav_path).name
    parent_name = Path(wav_path).parent.name
    if split and parent_name == split:
        rel = "renders/{}/{}/{}".format(engine_id, split, name)
    elif parent_name in ("train", "val", "test"):
        rel = "renders/{}/{}/{}".format(engine_id, parent_name, name)
    else:
        rel = "renders/{}/{}".format(engine_id, name)
    anchor = scene.get("mic_anchor")
    if not anchor:
        anchor = (mic_array or {}).get("anchor") or [float(v) / 2.0 for v in dims]
    snrs = [float(s["snr_db"]) for s in scene.get("sources", [])
            if s.get("snr_db") is not None]
    snr_value = round(sum(snrs) / len(snrs), 1) if snrs else scene.get("snr", "")
    return {
        "scene_id": scene.get("id", ""),
        "engine": engine_id,
        "split": split,
        "scenario": scene.get("scenario_label") or "+".join(scene.get("classes", [])),
        "room_x": dims[0], "room_y": dims[1], "room_z": dims[2],
        "abs_x0": abs6[0], "abs_x1": abs6[1], "abs_y0": abs6[2],
        "abs_y1": abs6[3], "abs_floor": abs6[4], "abs_ceiling": abs6[5],
        "t60": room.get("t60", ""),
        "motion": room.get("motion", ""),
        "held_out": int(bool(room.get("held_out"))),
        "snr_db": snr_value,
        "seed": scene.get("seed", ""),
        "duration_s": round(duration, 3),
        "sample_rate": rate,
        "sources": len(scene.get("sources", [])),
        "mic_radius": mic_radius,
        "mic_x": anchor[0] if len(anchor) > 0 else "",
        "mic_y": anchor[1] if len(anchor) > 1 else "",
        "mic_z": anchor[2] if len(anchor) > 2 else "",
        "file": rel,
    }


def index_payload(controller, mic_radius=0.05, mic_array=None):
    """Возвращает (rows, data) для scenes.csv/dataset.json по фактическим рендерам."""
    base = renders_dir(controller)
    scenes = {s["id"]: s for s in (controller.project.plan or {}).get("scenes", [])}
    rows, engines = [], []
    for folder in sorted(p for p in base.iterdir() if p.is_dir()):
        engine_id = folder.name
        engine_rows = []
        for wav in sorted(folder.rglob("*.wav")):
            if wav.name.endswith("_mic1.wav"):
                continue
            scene = scenes.get(wav.stem)
            if scene is None:
                continue
            engine_rows.append(scene_row(scene, engine_id, wav, mic_radius, mic_array))
        if engine_rows:
            engines.append(engine_id)
            rows.extend(engine_rows)
    rates = sorted({r["sample_rate"] for r in rows if r["sample_rate"]})
    positions = (mic_array or {}).get("positions") or MIC_OFFSETS
    data = {
        "generated": datetime.now().isoformat(timespec="seconds"),
        "project": controller.project.name,
        "engines": engines,
        "scenes": len(rows),
        "sample_rates": rates,
        "event_columns": EVENT_COLUMNS,
        "scene_columns": SCENE_COLUMNS,
        "time_base": "секунды от начала синтеза сцены",
        "units": {"distance": "m", "angles": "deg", "time": "s"},
        "coordinate_system": "правая, X вправо, Y вглубь, Z вверх; начало в углу комнаты",
        "split_folders": ["train", "val", "test"],
        "snr_rule": "у каждого источника свой snr_db относительно фонового шума",
        "microphones": {
            "name": (mic_array or {}).get("name", "Тетраэдр"),
            "count": len(positions),
            "radius": float(mic_radius),
            "scale": float((mic_array or {}).get("scale", 1.0)),
            "direction": (mic_array or {}).get("direction", [1.0, 0.0, 0.0]),
            "anchor": "случайная точка сцены (mic_x/mic_y/mic_z в scenes.csv) "
                      "или явная привязка массива",
            "channel_order": list(range(len(positions))),
            "offsets": positions,
            "position_rule": "привязка сцены + поворот(направление) * масштаб * offsets",
        },
        "representative_rule": "индекс источника внутри сцены, с 0",
    }
    return rows, data


def rebuild_index(controller, mic_radius=0.05, mic_array=None):
    """Пересобирает exports/scenes.csv и exports/dataset.json по файлам на диске."""
    rows, data = index_payload(controller, mic_radius, mic_array)
    out = exports_dir(controller)
    with (out / "scenes.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=SCENE_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    (out / "dataset.json").write_text(json.dumps(data, ensure_ascii=False, indent=2),
                                    encoding="utf-8")
    return rows

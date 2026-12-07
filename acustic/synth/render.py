# -*- coding: utf-8 -*-
"""Рендер сцены: клипы берутся из записей по разметке представителя."""

import csv
import json
from datetime import datetime
from pathlib import Path

import numpy as np

from ..audio.wavio import read_wav, WavReadError
from .base import fft_convolve, tetrahedron_mics
from .wavwrite import write_wav

CROSSFADE_MS = 8.0


class RenderError(Exception):
    pass


class SceneRenderer:
    def __init__(self, controller, engine, cfg):
        self.controller = controller
        self.engine = engine
        self.cfg = dict(cfg)
        self._audio_cache = {}

    def _clip(self, recording_id, clip_onset, length):
        if recording_id not in self._audio_cache:
            rec = self.controller.project.find_recording(recording_id)
            if rec is None:
                raise RenderError("Запись не найдена: " + str(recording_id))
            path = self.controller.resolve_recording_path(rec)
            try:
                self._audio_cache[recording_id] = read_wav(path)
            except WavReadError as exc:
                raise RenderError("Не удалось прочитать {}: {}".format(rec.file, exc))
        audio = self._audio_cache[recording_id]
        target_sr = int(self.cfg.get("sample_rate", audio.sample_rate))
        data = audio.data
        if target_sr != audio.sample_rate:
            factor = target_sr / float(audio.sample_rate)
            count = int(len(data) * factor)
            index = np.clip((np.arange(count) / factor).astype(np.int64), 0, len(data) - 1)
            data = data[index]
        start = int(clip_onset * target_sr)
        end = min(len(data), start + int(length * target_sr))
        if end <= start:
            return np.zeros(max(1, int(length * target_sr)), dtype=np.float32), target_sr
        return np.ascontiguousarray(data[start:end], dtype=np.float32), target_sr

    def render(self, scene, on_progress=None):
        cfg = self.cfg
        sr = int(cfg.get("sample_rate", 24000))
        duration = float(scene.get("duration", 6.0))
        total = int(duration * sr)
        ir_len = int(float(cfg.get("ir_duration", 1.4)) * sr)
        room = scene["room"]
        dims = [float(v) for v in room["dims"]]
        center = [dims[0] / 2.0, dims[1] / 2.0, dims[2] / 2.0]
        mics = tetrahedron_mics(center, float(cfg.get("mic_radius", 0.05)))
        segments = max(1, int(cfg.get("motion_segments", 3)))
        fade = int(CROSSFADE_MS / 1000.0 * sr)

        channels = [np.zeros(total + ir_len, dtype=np.float32) for _ in mics]
        sources = scene.get("sources", [])
        params = dict(cfg.get("engine_params", {}))
        params["seed"] = int(scene.get("seed", 7))
        params["mic_radius"] = float(cfg.get("mic_radius", 0.05))

        for s_index, source in enumerate(sources):
            onset = float(source["onset"])
            length = max(0.02, float(source["offset"]) - onset)
            clip, clip_sr = self._clip(source.get("recording_id", ""),
                                       float(source.get("clip_onset", 0.0)), length)
            if clip_sr != sr:
                raise RenderError("Несовпадение частот клипа и сцены")
            gain = 10.0 ** (float(source.get("gain_db", 0.0)) / 20.0)
            path = source.get("path") or [source.get("position")]

            per_segment = max(1, int(round(len(clip) / float(segments))))
            for m_index, mic in enumerate(mics):
                for k in range(segments):
                    a = k * per_segment
                    b = min(len(clip), (k + 1) * per_segment)
                    if b <= a:
                        continue
                    t0 = k / float(segments)
                    t1 = (k + 1) / float(segments)
                    pos = _lerp_path(path, (t0 + t1) / 2.0)
                    ir = self.engine.impulse_response(pos, mic, room, sr,
                                                      float(cfg.get("ir_duration", 1.4)), params)
                    piece = clip[a:b] * gain
                    if fade > 0 and len(piece) > 2 * fade:
                        window = np.ones(len(piece), dtype=np.float32)
                        ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
                        if k > 0:
                            window[:fade] = ramp
                        if k < segments - 1:
                            window[-fade:] = ramp[::-1]
                        piece = piece * window
                    y = fft_convolve(piece, ir)
                    start = int(onset * sr) + a
                    take = min(len(y), channels[m_index].size - start)
                    if take > 0:
                        channels[m_index][start:start + take] += y[:take]
            if on_progress:
                on_progress(s_index + 1, len(sources))

        noise_db = float(cfg.get("noise_db", -46.0))
        noise_amp = 10.0 ** (noise_db / 20.0)
        if noise_amp > 0:
            rng = np.random.RandomState(int(scene.get("seed", 7)) & 0x7FFFFFFF)
            raw = rng.standard_normal(total).astype(np.float32)
            filtered = _lowpass(raw)
            for m_index in range(len(channels)):
                channels[m_index][:total] += filtered * noise_amp

        overall = 10.0 ** (float(cfg.get("gain_db", -3.0)) / 20.0)
        out = []
        for ch in channels:
            trimmed = ch[:total] * overall
            peak = float(np.max(np.abs(trimmed))) if trimmed.size else 0.0
            if peak > 0.98:
                trimmed = trimmed * (0.98 / peak)
            out.append(trimmed.astype(np.float32))
        return {"channels": out, "sample_rate": sr, "duration": duration}


def _lowpass(raw):
    out = np.empty_like(raw)
    state = 0.0
    for i in range(raw.size):
        state += (raw[i] - state) * 0.25
        out[i] = state
    return out


def _lerp_path(path, t):
    if not path:
        return [1.0, 1.0, 1.0]
    if len(path) == 1:
        return list(path[0])
    x = min(1.0, max(0.0, t)) * (len(path) - 1)
    i = min(len(path) - 2, int(x))
    f = x - i
    return [path[i][k] + (path[i + 1][k] - path[i][k]) * f for k in range(3)]


def write_events_csv(path, scene):
    with open(str(path), "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["scene_id", "onset", "offset", "class_id", "representative_id",
                         "recording_id", "azimuth", "elevation", "distance", "split"])
        for source in scene.get("sources", []):
            doa = source.get("doa", {})
            writer.writerow([
                scene.get("id", ""), source["onset"], source["offset"],
                source["class_id"], source.get("representative_id", ""),
                source.get("recording_id", ""),
                doa.get("azimuth", ""), doa.get("elevation", ""), doa.get("distance", ""),
                source.get("split", ""),
            ])
    return path


def write_manifest(path, scene, cfg, engine_id, files, sample_rate):
    data = {
        "created": datetime.now().isoformat(timespec="seconds"),
        "scene": scene,
        "engine": engine_id,
        "config": cfg,
        "sample_rate": sample_rate,
        "channels": 4,
        "files": {k: str(v) for k, v in files.items()},
    }
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def renders_dir(controller):
    folder = controller.folder / "exports" / "renders"
    folder.mkdir(parents=True, exist_ok=True)
    return folder

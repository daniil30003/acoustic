# -*- coding: utf-8 -*-
"""
Рендер сцены через единый контракт движка: engine.ir(...) -> список IR по микрофонам.

Никакого собственного метода изображений: вся физика живёт в движках.
"""

import csv
import json
from pathlib import Path

import numpy as np

from ..audio.wavio import read_wav

MIC_OFFSETS = [
    [1.0, 1.0, 1.0], [-1.0, -1.0, 1.0], [-1.0, 1.0, -1.0], [1.0, -1.0, -1.0],
]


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


class SceneRenderer:
    def __init__(self, controller, engine, cfg):
        self.controller = controller
        self.engine = engine
        self.cfg = dict(cfg)

    def render(self, scene):
        sr = int(self.cfg.get("sample_rate", 16000))
        params = dict(self.cfg.get("engine_params") or {})
        radius = float(self.cfg.get("mic_radius", 0.05))
        duration = float(scene.get("duration", 6.0))
        total = int(duration * sr)
        channels = [np.zeros(total, dtype=np.float64) for _ in MIC_OFFSETS]

        room = scene.get("room", {})
        center = [room["dims"][0] / 2.0, room["dims"][1] / 2.0, room["dims"][2] / 2.0]
        mics = mic_positions(center, radius)

        for source in scene.get("sources", []):
            rec = self.controller.project.find_recording(source.get("recording_id", ""))
            if rec is None:
                continue
            audio = read_wav(self.controller.resolve_recording_path(rec))
            a = int(float(source.get("clip_onset", source.get("onset", 0.0))) * audio.sample_rate)
            length = int((float(source["offset"]) - float(source["onset"])) * sr)
            clip = audio.data[a:a + int(length * audio.sample_rate / float(sr))]
            if clip.size == 0:
                continue
            if audio.sample_rate != sr:
                factor = sr / float(audio.sample_rate)
                index = np.clip((np.arange(length) * factor).astype(int), 0, clip.size - 1)
                clip = clip[index]
            clip = clip * _db(float(source.get("gain_db", 0.0)))

            call_params = dict(params)
            call_params.setdefault("scene_duration", duration)
            irs = self.engine.ir(room, source.get("path") or [source.get("position", center)],
                                 mics, sr, call_params)
            start = int(float(source["onset"]) * sr)
            for ch, ir in zip(channels, irs):
                wet = _convolve(clip, ir)
                end = min(total, start + len(wet))
                ch[start:end] += wet[: end - start]

        peak = max(float(np.max(np.abs(ch))) for ch in channels) or 1.0
        gain = _db(float(self.cfg.get("gain_db", -3.0))) / max(1.0, peak)
        noise_db = float(self.cfg.get("noise_db", -46.0))
        rng = np.random.RandomState(int(scene.get("seed", 0)))
        noise = rng.standard_normal(total) * _db(noise_db)
        out = []
        for ch in channels:
            mixed = ch * gain + noise * 0.5
            out.append(np.clip(mixed, -1.0, 1.0).astype(np.float32))
        return {"channels": out, "sample_rate": sr}


def write_events_csv(path, scene):
    with open(str(path), "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(["onset", "offset", "representative_id", "class_id",
                         "azimuth", "elevation", "distance", "split"])
        for source in scene.get("sources", []):
            doa = source.get("doa", {})
            writer.writerow([source.get("onset", ""), source.get("offset", ""),
                             source.get("representative_id", ""), source.get("class_id", ""),
                             doa.get("azimuth", ""), doa.get("elevation", ""),
                             doa.get("distance", ""), source.get("split", "")])


def write_manifest(path, scene, cfg, engine_id, files, sample_rate):
    data = {
        "scene_id": scene.get("id", ""),
        "engine": engine_id,
        "sample_rate": sample_rate,
        "config": cfg,
        "room": scene.get("room", {}),
        "sources": scene.get("sources", []),
        "files": {key: str(value) for key, value in (files or {}).items()},
    }
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

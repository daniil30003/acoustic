#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Сравнение движков на одной и той же сцене.

Пишет renders/<движок>/<часть>/cmp_XXXX.wav — их подхватывает панель
«Сравнение движков» во вкладке «Синтез». Отчёт: exports/compare/report.csv|.md.
В режиме --project существующие рендеры сцены не перезаписываются: сравнение
пишется под именем --name (по умолчанию cmp_0001).

Примеры:
  python tools/compare_engines.py
  python tools/compare_engines.py --room 10 10 4 --absorption 0.2 --duration 5
  python tools/compare_engines.py --wav speech.wav --signal file
  python tools/compare_engines.py --project "Тестовый проект" --scene sc_0001
"""

import argparse
import csv
import json
import shutil
import sys
import tempfile
import time
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from acustic.model.project import ProjectController
from acustic.synth import registry
from acustic.synth.metrics import rir_metrics, correlation, normalize_peak
from acustic.synth.render import SceneRenderer, mic_positions
from acustic.synth.wavwrite import write_wav

COLUMNS = ["engine", "available", "reason", "cold_s", "warm_s", "rir_len",
           "peak", "rms", "first_ms", "expected_ms", "error_ms", "t60_s",
           "corr_vs_ref", "audio_peak", "audio_rms"]


def dry_signal(kind, seconds, rate, path=None):
    n = int(seconds * rate)
    if kind == "impulse":
        data = np.zeros(n, dtype=np.float32)
        i = int(0.05 * rate)
        if i < n:
            data[i] = 0.9
        return data, rate
    if kind == "file":
        from acustic.audio.wavio import read_wav
        audio = read_wav(path)
        data = audio.data[:n]
        if data.size < n:
            data = np.pad(data, (0, n - data.size))
        return data.astype(np.float32), int(audio.sample_rate)
    data = np.zeros(n, dtype=np.float32)
    burst = max(1, int(0.02 * rate))
    rng = np.random.RandomState(7)
    for start in (0.05, 0.55, 1.05):
        i = int(start * rate)
        if i + burst <= n:
            if kind == "click":
                data[i:i + burst] = rng.uniform(-0.8, 0.8, burst).astype(np.float32)
            elif kind == "sine":
                t = np.arange(burst) / float(rate)
                data[i:i + burst] = (0.7 * np.sin(2 * np.pi * 700 * t)).astype(np.float32)
            else:
                data[i:i + burst] = (0.6 * rng.standard_normal(burst)).astype(np.float32)
    return data, rate


def write_dry(path, data, rate):
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(rate))
        wf.writeframes((np.clip(data, -1, 1) * 32767).astype("<i2").tobytes())


def engine_dir(controller, engine_id, split=None):
    from acustic.synth import render
    return render.renders_dir(controller, engine_id, split or None)


def build_case(args, workspace):
    rate = int(args.sr)
    controller = ProjectController()
    if args.project:
        controller.open(args.project)
        scenes = (controller.project.plan or {}).get("scenes", [])
        scene = next((s for s in scenes if s["id"] == args.scene), None) if args.scene else None
        if scene is None and scenes and not args.scene:
            scene = scenes[0]
        if scene is None:
            raise SystemExit("Сцена не найдена в плане проекта: {}".format(args.scene or "(план пуст)"))
        scene = dict(scene)
        scene["source_scene_id"] = scene.get("id", "")
        scene["id"] = args.name
        scene.setdefault("scenario_label", " + ".join(scene.get("classes", [])))
        return controller, scene, rate
    data, rate = dry_signal(args.signal, args.duration, rate, args.wav)
    dry = workspace / "dry.wav"
    write_dry(dry, data, rate)
    controller.create(workspace / "proj", demo=False)
    controller.add_class("cmp", "Сравнение")
    rep = controller.add_representative("Проба", "cmp")
    rec = controller.add_recording_from_file(dry, copy=False)
    controller.add_marking(rec.id, rep.id, 0.0, args.duration)
    dims = [float(v) for v in args.room]
    alpha = float(args.absorption)
    abs6 = ([float(v) for v in args.abs6] if getattr(args, "abs6", None)
            else [alpha] * 6)
    alpha = sum(abs6) / len(abs6)
    center = [d / 2.0 for d in dims]
    position = [center[0] + args.distance, center[1], center[2] + 0.3]
    scene = {
        "id": args.name, "classes": ["cmp"], "split": "train", "duration": float(args.duration),
        "seed": 7, "snr": float(args.snr),
        "room": {"id": "cmp", "cell": "cmp", "dims": dims, "reflect": 1.0 - alpha,
                 "abs6": abs6, "t60": 0.0, "motion": "static", "held_out": False},
        "sources": [{
            "representative_id": rep.id, "class_id": "cmp", "recording_id": rec.id,
            "onset": 0.0, "offset": float(args.duration), "clip_onset": 0.0,
            "gain_db": 0.0, "path": [position], "position": position, "motion": "static",
            "doa": {"azimuth": 0.0, "elevation": 0.0, "distance": args.distance},
            "split": "train"}],
    }
    return controller, scene, rate


def main(argv=None):
    parser = argparse.ArgumentParser(description="Сравнение движков комнаты")
    parser.add_argument("--room", nargs=3, type=float, default=[5.0, 4.0, 3.0])
    parser.add_argument("--absorption", type=float, default=0.3)
    parser.add_argument("--duration", type=float, default=3.0)
    parser.add_argument("--distance", type=float, default=1.5)
    parser.add_argument("--sr", type=int, default=16000)
    parser.add_argument("--snr", type=float, default=40.0)
    parser.add_argument("--ir", type=float, default=1.5, help="длина импульса, с")
    parser.add_argument("--order", type=int, default=10)
    parser.add_argument("--signal",
                        choices=("click", "sine", "noise", "file", "impulse"),
                        default="click")
    parser.add_argument("--wav", default=None)
    parser.add_argument("--project", default=None)
    parser.add_argument("--scene", default=None)
    parser.add_argument("--name", default="cmp_0001")
    parser.add_argument("--abs6", nargs=6, type=float, default=None,
                        metavar=("X0", "X1", "Y0", "Y1", "ПОЛ", "ПОТОЛОК"),
                        help="поглощение по поверхностям вместо общего")
    parser.add_argument("--rir-audio", action="store_true",
                        help="писать сам импульсный отклик как WAV")
    parser.add_argument("--raw-preview", action="store_true",
                        help="не нормировать превью (слышно разницу 1/r)")
    args = parser.parse_args(argv)
    if args.signal == "file" and not args.wav:
        parser.error("--signal file требует --wav")

    if args.project:
        workspace = Path(tempfile.mkdtemp(prefix="acustic_compare_"))
    else:
        workspace = ROOT / "exports" / "compare_workspace"
        if workspace.exists():
            shutil.rmtree(workspace)
        workspace.mkdir(parents=True, exist_ok=True)
    controller, scene, rate = build_case(args, workspace)
    out_root = Path(controller.folder) / "exports"
    report_dir = out_root / "compare"
    report_dir.mkdir(parents=True, exist_ok=True)

    from acustic.synth.render import array_setup
    dims = scene["room"]["dims"]
    mics, anchor, _spec = array_setup(scene, {})
    source = scene["sources"][0]
    position = source["position"]
    # Пишем RIR для mics[0], поэтому и ожидаемая задержка — до mics[0], не до anchor.
    distance = float(np.linalg.norm(np.asarray(position) - np.asarray(mics[0])))
    abs6 = scene["room"].get("abs6") or []
    actual_absorption = (sum(abs6) / 6.0 if abs6 else
                         1.0 - float(scene["room"].get("reflect", 0.5)))
    actual_duration = float(scene.get("duration", args.duration))
    params = {"max_order": args.order, "rir_duration": args.ir,
              "scene_duration": actual_duration}
    cfg = {"sample_rate": rate, "ir_duration": args.ir, "mic_radius": 0.05,
           "motion_segments": 1, "gain_db": 0.0, "mic_anchor": scene.get("mic_anchor"),
           "engine_params": {"max_order": args.order}}

    rows, reference = [], None
    for engine in registry.engines():
        row = {key: "" for key in COLUMNS}
        row["engine"] = engine.id
        try:
            available = engine.available()
            reason = "" if available else (getattr(engine, "reason", "") or "недоступен")
        except Exception as exc:
            available, reason = False, str(exc)
        row["available"] = int(bool(available))
        row["reason"] = reason
        if not available:
            rows.append(row)
            print("{:16s} недоступен — {}".format(engine.id, reason))
            continue
        try:
            started = time.perf_counter()
            irs = engine.ir(scene["room"], [position], mics, rate, dict(params))
            cold = time.perf_counter() - started
            started = time.perf_counter()
            engine.ir(scene["room"], [position], mics, rate, dict(params))
            warm = time.perf_counter() - started
            metrics = rir_metrics(irs[0], rate, distance)
            row.update({
                "cold_s": round(cold, 4), "warm_s": round(warm, 4),
                "rir_len": metrics["length"],
                "peak": round(metrics["peak"], 6), "rms": round(metrics["rms"], 6),
                "first_ms": None if metrics["first_arrival_ms"] is None
                else round(metrics["first_arrival_ms"], 3),
                "expected_ms": None if metrics["expected_first_ms"] is None
                else round(metrics["expected_first_ms"], 3),
                "error_ms": None if metrics["arrival_error_ms"] is None
                else round(metrics["arrival_error_ms"], 3),
                "t60_s": round(metrics["t60_s"], 3),
            })
            if reference is None:
                reference = irs[0]
                row["corr_vs_ref"] = 1.0
            else:
                row["corr_vs_ref"] = round(correlation(reference, irs[0], rate), 4)

            result = SceneRenderer(controller, engine, cfg).render(scene)
            channels = result["channels"]
            folder = engine_dir(controller, engine.id, scene.get("split", ""))
            # Только основной WAV сцены сравнения; без _mic1 и без перезаписи
            # существующих рендеров проекта.
            write_wav(folder / (scene["id"] + ".wav"), channels, result["sample_rate"])
            if getattr(args, "rir_audio", False):
                write_wav(folder / (scene["id"] + "_rir.wav"),
                          [normalize_peak([irs[0]])[0]], rate)
            row["audio_peak"] = round(float(np.max(np.abs(channels[0]))), 6)
            row["audio_rms"] = round(float(np.sqrt(np.mean(channels[0] ** 2))), 6)
            print("{:16s} холодный {:.3f} с  тёплый {:.3f} с  T60≈{:.2f} с  corr={}".format(
                engine.id, cold, warm, metrics["t60_s"], row["corr_vs_ref"]))
        except Exception as exc:
            row["reason"] = "{}: {}".format(type(exc).__name__, exc)
            print("{:16s} ошибка — {}".format(engine.id, row["reason"]))
        rows.append(row)

    with (report_dir / "report.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    lines = ["# Сравнение движков", "",
             "Комната: {} м, поглощение {:.3f}, источник {:.2f} м, {} Гц, {} с".format(
                 " x ".join(str(v) for v in dims), actual_absorption,
                 distance, rate, actual_duration),
             "Превью: {}".format("без нормировки" if args.raw_preview
                                 else "нормировано по пику"), "",
             "| " + " | ".join(COLUMNS) + " |",
             "|" + "|".join(["---"] * len(COLUMNS)) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(str(row.get(k, "")) for k in COLUMNS) + " |")
    (report_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (report_dir / "report.json").write_text(
        json.dumps({"scene": scene["id"], "rows": rows}, ensure_ascii=False, indent=2),
        encoding="utf-8")

    if args.project:
        shutil.rmtree(workspace, ignore_errors=True)
    print("\nОтчёт: {}".format(report_dir / "report.md"))
    print("Слушать: вкладка «Синтез» -> Сравнение движков -> сцена {}".format(scene["id"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Замеры времени и корректности по комнатам, длительностям и движкам.

Повторяет методику отчёта: три помещения, три длительности, шаг позиции 0.05 с,
10 траекторий, микрофонный массив в центре комнаты. Отдельно выделяется
предподсчёт (холодный вызов минус тёплый) и онлайн-расчёт на траекторию.

Запуск:
    python tools/bench_engines.py
    python tools/bench_engines.py --trajectories 3 --durations 3 5
Отчёт: exports/bench/report.csv и report.md
"""

import argparse
import csv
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
from acustic.synth.arrays import place_array, preset_by_id
from acustic.synth.metrics import rir_metrics, correlation

ROOMS = [("Малое", [5.0, 5.0, 3.0], 0.25, 0.5, 0.005),
         ("Среднее", [10.0, 10.0, 4.0], 0.20, 1.0, 0.005),
         ("Большое", [40.0, 25.0, 15.0], 0.05, 3.0, 0.05)]
COLUMNS = ["room", "duration_s", "positions", "engine", "available", "reason",
           "precompute_s", "online_s", "total_s", "rir_len", "first_ms",
           "expected_ms", "error_ms", "t60_s", "corr_vs_ref"]


def trajectory(center, count, radius=1.5):
    rng = np.random.RandomState(7)
    points = []
    for i in range(count):
        angle = 2.0 * np.pi * i / max(1, count)
        points.append([center[0] + radius * np.cos(angle),
                       center[1] + radius * np.sin(angle),
                       center[2] + 0.2 * rng.uniform(-1, 1)])
    return points


def main(argv=None):
    parser = argparse.ArgumentParser(description="Замеры движков")
    parser.add_argument("--durations", nargs="+", type=float, default=[3.0, 5.0, 20.0])
    parser.add_argument("--step", type=float, default=0.05)
    parser.add_argument("--trajectories", type=int, default=10)
    parser.add_argument("--sr", type=int, default=16000)
    parser.add_argument("--ir", type=float, default=1.5)
    parser.add_argument("--order", type=int, default=10)
    parser.add_argument("--array", default="tetra4")
    parser.add_argument("--scale", type=float, default=1.0)
    args = parser.parse_args(argv)

    out = ROOT / "exports" / "bench"
    out.mkdir(parents=True, exist_ok=True)
    spec = preset_by_id(args.array)
    rows = []
    for title, dims, alpha, patch, threshold in ROOMS:
        center = [d / 2.0 for d in dims]
        mics = place_array(spec["positions"], center, scale=args.scale)
        room = {"dims": dims, "reflect": 1.0 - alpha, "abs6": [alpha] * 6}
        params = {"max_order": args.order, "rir_duration": args.ir,
                  "patch_size": patch, "energy_threshold": threshold}
        reference = None
        for duration in args.durations:
            count = max(2, int(round(duration / args.step)))
            path = trajectory(center, count)
            distance = float(np.linalg.norm(np.asarray(path[0]) - np.asarray(mics[0])))
            for engine in registry.engines():
                row = {k: "" for k in COLUMNS}
                row.update({"room": title, "duration_s": duration, "positions": count,
                            "engine": engine.id})
                try:
                    available = engine.available()
                    reason = "" if available else (getattr(engine, "reason", "") or "недоступен")
                except Exception as exc:
                    available, reason = False, str(exc)
                row["available"] = int(bool(available))
                row["reason"] = reason
                if not available:
                    rows.append(row)
                    print("{} {} {} с: недоступен".format(title, engine.id, duration))
                    continue
                try:
                    started = time.perf_counter()
                    engine.ir(room, [path[0]], mics, args.sr, dict(params))
                    cold = time.perf_counter() - started
                    started = time.perf_counter()
                    single = engine.ir(room, [path[0]], mics, args.sr, dict(params))
                    warm = time.perf_counter() - started
                    started = time.perf_counter()
                    engine.ir(room, path, mics, args.sr, dict(params))
                    online = time.perf_counter() - started
                    precompute = max(0.0, cold - warm)
                    total = precompute + args.trajectories * online
                    metrics = rir_metrics(single[0], args.sr, distance)
                    if reference is None:
                        reference = single[0]
                        corr = 1.0
                    else:
                        corr = correlation(reference, single[0], args.sr)
                    row.update({
                        "precompute_s": round(precompute, 4),
                        "online_s": round(online, 4),
                        "total_s": round(total, 3),
                        "rir_len": metrics["length"],
                        "first_ms": None if metrics["first_arrival_ms"] is None
                        else round(metrics["first_arrival_ms"], 3),
                        "expected_ms": None if metrics["expected_first_ms"] is None
                        else round(metrics["expected_first_ms"], 3),
                        "error_ms": None if metrics["arrival_error_ms"] is None
                        else round(metrics["arrival_error_ms"], 3),
                        "t60_s": round(metrics["t60_s"], 3),
                        "corr_vs_ref": round(corr, 4)})
                    print("{} {} {} с: предподсчёт {:.3f}, онлайн {:.3f}, всего {:.2f}".format(
                        title, engine.id, duration, precompute, online, total))
                except Exception as exc:
                    row["reason"] = "{}: {}".format(type(exc).__name__, exc)
                    print("{} {}: ошибка — {}".format(title, engine.id, row["reason"]))
                rows.append(row)

    with (out / "report.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    lines = ["# Замеры движков", "",
             "Шаг позиции {} с, траекторий {}, частота {} Гц, массив {} (масштаб {}).".format(
                 args.step, args.trajectories, args.sr, spec["name"], args.scale),
             "Время в секундах. total = холодный вызов + траектории * онлайн.", "",
             "| " + " | ".join(COLUMNS) + " |",
             "|" + "|".join(["---"] * len(COLUMNS)) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(str(row.get(k, "")) for k in COLUMNS) + " |")
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\nОтчёт: {}".format(out / "report.md"))
    return 0


if __name__ == "__main__":
    sys.exit(main())

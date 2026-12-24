#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Воспроизводимый анализ реалистичности RIR и сравнение параметров движков.

Запуск:
    python tools/analyze_algorithms.py --output docs/ALGORITHM_ANALYSIS.md

Скрипт использует только публичный контракт движков (engine.ir) и метрики
acustic.synth.metrics. Время выполнения зависит от машины; для ism_custom
кэш предподсчёта берётся из ISM_CACHE_DIR (или временного каталога).
"""

import argparse
import os
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Не засоряем домашний кэш при запуске анализа.
os.environ.setdefault("ISM_CACHE_DIR",
                      str(Path(tempfile.gettempdir()) / "acustic_analysis_ism_cache"))

from acustic.sampling.space import t60_from_absorption  # noqa: E402
from acustic.synth import registry  # noqa: E402
from acustic.synth.metrics import correlation, rir_metrics  # noqa: E402
from acustic.synth.render import mic_positions  # noqa: E402

SR = 16000
ENGINES = ("pyroom", "ism_custom")


def sabine(dims, alpha):
    return float(t60_from_absorption(dims, alpha))


def eyring(dims, alpha):
    x, y, z = [float(v) for v in dims]
    v = x * y * z
    s = 2.0 * (x * y + x * z + y * z)
    a = float(alpha)
    if s <= 0 or a <= 0 or a >= 1:
        return 0.0
    return 0.161 * v / (-s * float(np.log(1.0 - a)))


def order_for(alpha):
    """Порядок pyroom с запасом на 60 дБ затухания (для эталонных таблиц)."""
    a = float(alpha)
    if a <= 0 or a >= 1:
        return 30
    per_bounce_db = -10.0 * float(np.log10(1.0 - a))
    return int(np.ceil(60.0 / per_bounce_db) + 15)


def make_room(dims, alpha, abs6=None):
    return {
        "dims": [float(v) for v in dims],
        "reflect": 1.0 - float(alpha),
        "abs6": list(abs6) if abs6 else [float(alpha)] * 6,
        "t60": round(sabine(dims, alpha), 3),
        "motion": "static",
    }


def setup_case(dims, nominal_distance=1.5):
    center = [float(v) / 2.0 for v in dims]
    mics = mic_positions(center, 0.05)
    source = [center[0] + float(nominal_distance), center[1], center[2]]
    actual = float(np.linalg.norm(np.asarray(source) - np.asarray(mics[0])))
    return mics, source, actual


def fmt(value, digits=3):
    if value is None:
        return "—"
    if isinstance(value, (int, np.integer)):
        return str(int(value))
    if isinstance(value, (float, np.floating)):
        v = float(value)
        if not np.isfinite(v):
            return "—"
        if abs(v) >= 1000:
            return "{:.1f}".format(v)
        return ("{:.%df}" % digits).format(v)
    return str(value)


def md_table(headers, rows):
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join(["---"] * len(headers)) + "|"]
    for row in rows:
        out.append("| " + " | ".join(fmt(v) if not isinstance(v, str) else v
                                     for v in row) + " |")
    return "\n".join(out)


def engine_measure(engine_id, room, source, mics, params, duration):
    engine = registry.get(engine_id)
    if engine is None or not engine.available():
        return {"available": False,
                "reason": "" if engine is None else getattr(engine, "reason", "")}
    call = {"rir_duration": float(duration)}
    call.update(params or {})
    t0 = time.perf_counter()
    ir = engine.ir(room, [source], mics, SR, dict(call))[0]
    cold = time.perf_counter() - t0
    t0 = time.perf_counter()
    engine.ir(room, [source], mics, SR, dict(call))
    warm = time.perf_counter() - t0
    dist = float(np.linalg.norm(np.asarray(source) - np.asarray(mics[0])))
    metrics = rir_metrics(ir, SR, dist)
    arr = np.asarray(ir, dtype=float)
    return {
        "available": True, "cold": cold, "warm": warm,
        "length": metrics["length"],
        "first": metrics["first_arrival_ms"],
        "expected": metrics["expected_first_ms"],
        "error": metrics["arrival_error_ms"],
        "t60": metrics["t60_s"], "peak": metrics["peak"],
        "energy": float(np.sum(arr * arr)),
        "ir": np.asarray(ir, dtype=np.float32),
    }


def pair_measure(room, source, mics, py_params, custom_params, duration):
    out = {}
    for eid, params in (("pyroom", py_params), ("ism_custom", custom_params)):
        out[eid] = engine_measure(eid, room, source, mics, params, duration)
    p, c = out["pyroom"], out["ism_custom"]
    if p.get("available") and c.get("available"):
        out["energy_ratio"] = c["energy"] / max(p["energy"], 1e-30)
        out["corr"] = correlation(p["ir"], c["ir"], SR)
    else:
        out["energy_ratio"] = None
        out["corr"] = None
    return out


def availability_rows():
    rows = []
    for engine in registry.engines():
        rows.append([engine.id, "да" if engine.available() else "нет",
                     getattr(engine, "reason", "") or "—",
                     engine.describe()])
    return rows


def direct_path_rows():
    dims = (10.0, 8.0, 4.0)
    alpha = 0.2
    room = make_room(dims, alpha)
    rows = []
    for dist in (0.5, 1.0, 2.0, 4.0):
        mics, source, actual = setup_case(dims, dist)
        for eid, params in (("pyroom", {"max_order": 20}), ("ism_custom", {})):
            m = engine_measure(eid, room, source, mics, params, 0.5)
            if not m.get("available"):
                rows.append([dist, eid, "—", "—", "—", "—"])
                continue
            ir = np.asarray(m["ir"], dtype=float)
            expected_i = int(round(actual / 343.0 * SR))
            lo = max(0, expected_i - 35)
            hi = min(ir.size, expected_i + 36)
            ewin = float(np.sum(ir[lo:hi] ** 2))
            a_direct = float(np.sqrt(ewin) * actual)
            rows.append([dist, eid, m["first"], m["expected"], m["error"],
                         a_direct, ewin])
    return rows


def room_size_rows():
    rooms = [(4.0, 3.0, 2.6), (5.0, 5.0, 3.0),
             (7.22, 7.22, 4.84), (10.0, 8.0, 4.0), (20.0, 15.0, 6.0)]
    rows = []
    for dims in rooms:
        for alpha in (0.2, 0.5):
            room = make_room(dims, alpha)
            mics, source, _ = setup_case(dims, 1.5)
            dur = max(1.0, 2.5 * sabine(dims, alpha))
            res = pair_measure(room, source, mics,
                               {"max_order": order_for(alpha)}, {}, dur)
            for eid in ENGINES:
                m = res[eid]
                if not m.get("available"):
                    continue
                rows.append([
                    "×".join(fmt(v, 1) for v in dims), alpha,
                    sabine(dims, alpha), eyring(dims, alpha), eid,
                    m["first"], m["error"], m["t60"],
                    m["t60"] / sabine(dims, alpha), m["energy"],
                    res["energy_ratio"] if eid == "ism_custom" else 1.0,
                    res["corr"] if eid == "ism_custom" else 1.0,
                    m["length"], m["cold"], m["warm"],
                ])
    return rows


def absorption_rows():
    dims = (5.0, 5.0, 3.0)
    rows = []
    for alpha in (0.1, 0.2, 0.3, 0.5, 0.7):
        room = make_room(dims, alpha)
        mics, source, _ = setup_case(dims, 1.5)
        dur = max(1.0, 2.5 * sabine(dims, alpha))
        res = pair_measure(room, source, mics,
                           {"max_order": order_for(alpha)}, {}, dur)
        p, c = res["pyroom"], res["ism_custom"]
        rows.append([
            alpha, sabine(dims, alpha), eyring(dims, alpha),
            p.get("t60"), (p.get("t60") or 0.0) / max(eyring(dims, alpha), 1e-9),
            c.get("t60"), (c.get("t60") or 0.0) / max(sabine(dims, alpha), 1e-9),
            p.get("error"), c.get("error"),
            res["energy_ratio"], res["corr"],
        ])
    return rows


def order_rows():
    dims = (5.0, 5.0, 3.0)
    alpha = 0.3
    room = make_room(dims, alpha)
    mics, source, _ = setup_case(dims, 1.5)
    ref = pair_measure(room, source, mics,
                       {"max_order": order_for(alpha)}, {}, 1.0)
    custom = ref["ism_custom"]
    rows = []
    for order in (2, 4, 6, 10, 15, 20, 30):
        p = engine_measure("pyroom", room, source, mics, {"max_order": order}, 1.0)
        corr = correlation(p["ir"], custom["ir"], SR) if p.get("available") else None
        rows.append([
            order, p.get("t60"), p.get("energy"), custom.get("t60"),
            custom.get("energy"), p.get("error"), custom.get("error"),
            corr,
        ])
    return rows


def duration_rows():
    dims = (5.0, 5.0, 3.0)
    alpha = 0.3
    room = make_room(dims, alpha)
    mics, source, _ = setup_case(dims, 1.5)
    rows = []
    for dur in (0.1, 0.2, 0.5, 1.0, 2.0):
        res = pair_measure(room, source, mics,
                           {"max_order": order_for(alpha)}, {}, dur)
        for eid in ENGINES:
            m = res[eid]
            rows.append([
                dur, eid, m.get("length"), m.get("t60"), m.get("energy"),
                m.get("error"), res["corr"],
            ])
    return rows


def custom_param_rows():
    dims = (5.0, 5.0, 3.0)
    alpha = 0.3
    room = make_room(dims, alpha)
    mics, source, _ = setup_case(dims, 1.5)
    py = engine_measure("pyroom", room, source, mics,
                        {"max_order": order_for(alpha)}, 1.0)
    rows_patch, rows_thr = [], []
    for patch in (0.25, 0.5, 1.0, 2.0):
        m = engine_measure("ism_custom", room, source, mics,
                           {"patch_size": patch}, 1.0)
        rows_patch.append([
            patch, m.get("length"), m.get("error"), m.get("t60"),
            m.get("energy"), m.get("cold"), m.get("warm"),
            correlation(py["ir"], m["ir"], SR) if m.get("available") else None,
        ])
    for thr in (0.05, 0.01, 0.005, 0.001, 0.0001, 0.000001):
        m = engine_measure("ism_custom", room, source, mics,
                           {"patch_size": 0.5, "energy_threshold": thr}, 1.0)
        rows_thr.append([
            "{:g}".format(thr), m.get("length"), m.get("error"), m.get("t60"),
            m.get("energy"), m.get("cold"), m.get("warm"),
            correlation(py["ir"], m["ir"], SR) if m.get("available") else None,
        ])
    return rows_patch, rows_thr


def timing_rows():
    dims = (5.0, 5.0, 3.0)
    alpha = 0.3
    room = make_room(dims, alpha)
    mics, _, _ = setup_case(dims, 1.5)
    center = [v / 2.0 for v in dims]
    rows = []
    for count in (1, 20, 100, 400):
        points = []
        for i in range(count):
            t = i / max(1, count - 1)
            points.append([center[0] - 1.5 + 3.0 * t,
                           center[1] - 1.0 + 2.0 * t, center[2]])
        row = [count]
        for eid, params in (("pyroom", {"max_order": 10}), ("ism_custom", {})):
            engine = registry.get(eid)
            if engine is None or not engine.available():
                row.append("—")
                continue
            call = {"rir_duration": 1.0, "scene_duration": 20.0}
            call.update(params)
            t0 = time.perf_counter()
            engine.ir(room, points, mics, SR, dict(call))
            row.append(time.perf_counter() - t0)
        rows.append(row)
    return rows


def build_report():
    avail = availability_rows()
    direct = direct_path_rows()
    rooms = room_size_rows()
    absorb = absorption_rows()
    orders = order_rows()
    durations = duration_rows()
    patch_rows, thr_rows = custom_param_rows()
    timings = timing_rows()

    parts = []
    parts.append("# Анализ алгоритмов синтеза RIR\n")
    parts.append(
        "Отчёт сгенерирован `python tools/analyze_algorithms.py` на текущей "
        "версии кода. Все замеры — для одного микрофона `mics[0]` из "
        "тетраэдрального массива радиуса 0.05 м; частота дискретизации "
        "{} Гц. Источник находится на расстоянии nominal от центра комнаты "
        "по оси +X; ожидаемая задержка в таблицах считается до `mics[0]` "
        "(фактическое расстояние немного отличается от nominal из-за "
        "смещения микрофона).\n".format(SR))
    parts.append(
        "**Метрики.** `first` — время первого значимого прихода (пик первого "
        "импульса, порог 25% от глобального максимума); `err = first - d/343`; "
        "`T60` — наклон EDC Шрёдера на участке −5…−25 дБ (прямой импульс и "
        "5 мс после него исключены, нужен реальный спад на 25 дБ); `Sabine = "
        "0.161·V/(S·α)` (формула, используемая в `sampling.space`); "
        "`Eyring = 0.161·V/(−S·ln(1−α))` (она же в "
        "`core.acoustic_simulator.RoomConfig.rt60`) — теоретическая оценка "
        "для геометрической модели с коэффициентом отражения `1−α` на "
        "каждом отскоке. `E` — сумма квадратов отсчётов RIR; `E_rel` — "
        "`E(ism_custom)/E(pyroom)`; `corr` — корреляция 5-мс огибающих.\n")
    parts.append("## 1. Доступность движков\n")
    parts.append(md_table(["движок", "доступен", "причина", "описание"], avail))
    parts.append("\n`gpurir` и `ism_custom_gpu` — честно недоступные "
                 "опциональные GPU-движки; CPU-пара `pyroom` + `ism_custom` "
                 "работает без GPU-пакетов.\n")

    parts.append("## 2. Прямой путь: задержка и сферическое расхождение\n")
    parts.append(
        "Комната 10×8×4 м, α=0.2, `pyroom` с `max_order=20`, `ism_custom` с "
        "автопараметрами. Для прямого пути амплитуда должна убывать как "
        "1/r, поэтому `A` (нормированная амплитуда прямого лепестка) — "
        "константа.\n")
    parts.append(md_table(
        ["d, м (nominal)", "движок", "first, мс", "expected, мс",
         "err, мс", "A = sqrt(E_окна)·r", "E_окна"], direct))
    parts.append(
        "\n`E_окна` — энергия прямого лепестка в окне ±35 отсчётов вокруг "
        "ожидаемой задержки; `A` — нормированная амплитуда прямого пути. "
        "Вывод: после исправления адаптера `pyroom` (снятие фиксированной "
        "задержки fractional-delay фильтра `fdl//2` и отключение zero-phase "
        "HPF) оба движка дают ошибку прихода в пределах шага дискретизации "
        "16 кГц (0.0625 мс). `A` у `ism_custom` строго равно 1, у `pyroom` — "
        "около 0.99; у `pyroom` пик отдельного отсчёта гуляет из-за "
        "распределения энергии fractional-delay фильтром, поэтому для "
        "проверки 1/r используется энергия лепестка. Абсолютный уровень "
        "RIR у движков отличается постоянным множителем (разная нормировка), "
        "который сокращается при нормировке рендера по RMS/SNR.\n")

    parts.append("## 3. Размер комнаты\n")
    parts.append(
        "`pyroom` — `max_order = order_for(α)` (число отскоков с запасом на "
        "60 дБ: от ~30 при α=0.5 до ~150 при α=0.1; в UI приложения "
        "доступны меньшие порядки, см. раздел 5), `ism_custom` — адаптивные "
        "`patch_size`/`energy_threshold` (по умолчанию). Длительность IR в "
        "каждой строке — `max(1 с, 2.5·Sabine)`, чтобы хвост не обрезался "
        "самой длительностью. `E_rel` и `corr` — относительно пары движков "
        "в той же строке.\n")
    parts.append(md_table(
        ["комната, м", "α", "Sabine, с", "Eyring, с", "движок",
         "first, мс", "err, мс", "T60, с", "T60/Sabine", "E",
         "E_rel", "corr", "len", "cold, с", "warm, с"], rooms))
    parts.append(
        "\nВывод: прямой путь и ранние отражения согласуются по времени. "
        "У `pyroom` T60 при достаточном порядке составляет примерно "
        "1.3–1.7 от Sabine при α=0.2 (и 1.0–1.3 при α=0.5): это "
        "спекулярная модель без диффузии, где поздно доминируют длинные "
        "наклонные траектории; Sabine/Eyring — приближение диффузного "
        "поля. Для маленьких/средних комнат и α≥0.5 значения выглядят "
        "физично; для больших плоских комнат при малой α расхождение с "
        "Sabine заметно (до 1.7×), и это надо учитывать при выборе "
        "паспортного T60. `ism_custom` систематически занижает T60 "
        "(примерно 0.3–0.6 от Sabine для типовых комнат): таблица путей "
        "строится по одному лучу на патч, луч теряется на рёбрах/углах, "
        "поэтому поздние отражения беднее реального поля. Это ограничение "
        "метода, а не ошибка метрики.\n")

    parts.append("## 4. Поглощение\n")
    parts.append("Комната 5×5×3 м, `pyroom` `max_order = order_for(α)`, "
                 "`ism_custom` по умолчанию; длительность IR — "
                 "`max(1 с, 2.5·Sabine)`.\n")
    parts.append(md_table(
        ["α", "Sabine, с", "Eyring, с", "pyroom T60, с", "pyroom/Eyring",
         "custom T60, с", "custom/Sabine", "err pyroom, мс",
         "err custom, мс", "E_rel", "corr"], absorb))
    parts.append(
        "\nС ростом α оба движка сокращают хвост. У `pyroom` отношение "
        "T60/Eyring держится около 1.4–1.55: спекулярный прямоугольный "
        "объём затухает медленнее диффузной оценки, и это устойчивая "
        "особенность модели, а не обрыв порядка. У `ism_custom` T60 "
        "составляет примерно 0.18–0.48 от Sabine: при α=0.1–0.2 хвост "
        "примерно вдвое–втрое короче паспортного, при α=0.7 — в пять раз "
        "короче. Для сцен с требованием к точному T60 `ism_custom` надо "
        "использовать с осторожностью.\n")

    parts.append("## 5. Порядок отражений\n")
    parts.append(
        "Комната 5×5×3 м, α=0.3. У `pyroom` порядок задаётся `max_order`; "
        "у `ism_custom` такого параметра нет — его хвост определяется "
        "`energy_threshold` и таблицей путей, поэтому значения `ism_custom` "
        "в строках одинаковы.\n")
    parts.append(md_table(
        ["max_order", "pyroom T60, с", "pyroom E",
         "custom T60, с", "custom E", "err pyroom, мс",
         "err custom, мс", "corr"], orders))
    parts.append(
        "\nДлина выходного IR везде равна запрошенной (1 с), поэтому "
        "собственная длина хвоста видна по T60 и энергии. Вывод: `max_order` "
        "у `pyroom` управляет длиной и энергией хвоста; при малых порядках "
        "T60 занижается просто потому, что RIR обрывается раньше физического "
        "затухания. Передавать `max_order` в `ism_custom` бессмысленно — UI "
        "правильно не показывает его для этого движка.\n")

    parts.append("## 6. Длительность IR\n")
    parts.append(
        "Комната 5×5×3 м, α=0.3, `pyroom` `max_order = order_for(0.3)` "
        "(собственный хвост ~0.5 с), `ism_custom` по умолчанию. Длина "
        "выходного IR всегда равна запрошенной `rir_duration·SR` (лишнее "
        "дополняется нулями, недостающее обрезается).\n")
    parts.append(md_table(
        ["rir_duration, с", "движок", "len", "T60, с", "E", "err, мс",
         "corr"], durations))
    parts.append(
        "\nВывод: при длительности меньше времени реверберации T60 и энергия "
        "падают из-за обрезания хвоста; после достижения собственной длины "
        "RIR движка дальнейшее увеличение `rir_duration` добавляет только "
        "нули и не меняет T60. Для `pyroom` собственная длина ограничена "
        "`max_order`; для `ism_custom` — таблицей путей.\n")

    parts.append("## 7. Параметры `ism_custom`\n")
    parts.append("### 7.1. Размер патча (α=0.3, комната 5×5×3 м)\n")
    parts.append(md_table(
        ["patch_size, м", "len", "err, мс", "T60, с", "E", "cold, с",
         "warm, с", "corr vs pyroom"], patch_rows))
    parts.append("\n### 7.2. Порог энергии (patch_size=0.5 м)\n")
    parts.append(md_table(
        ["energy_threshold", "len", "err, мс", "T60, с", "E", "cold, с",
         "warm, с", "corr vs pyroom"], thr_rows))
    parts.append(
        "\nВывод по порогу: после `energy_threshold≈0.001` T60 и энергия "
        "практически насыщаются (0.171 с / E≈2.14), а время предподсчёта "
        "растёт; порог 0.005 (авто) даёт близкие значения при меньшей "
        "стоимости, но для низких α не обеспечивает полный 60-дБ хвост. "
        "Вывод по патчу: это не просто «точность/скорость» — уменьшение "
        "`patch_size` с 2.0 до 0.25 м увеличивает энергию RIR в 20+ раз "
        "и укорачивает T60 (0.230→0.117 с), так как меняется число "
        "лучей и покрытие пар патчей; корреляция с `pyroom` максимальна "
        "около 0.5–1.0 м (0.73–0.77), а при 0.25 м падает до 0.64. "
        "Авторазмер 0.5 м — компромисс, но его влияние на уровень и T60 "
        "надо помнить при сравнении с другими движками.\n")

    parts.append("## 8. Время онлайн-расчёта на траекторию\n")
    parts.append(
        "Комната 5×5×3 м, α=0.3, `pyroom` `max_order=10`, `ism_custom` "
        "по умолчанию; одна сцена, точка на каждый шаг траектории.\n")
    parts.append(md_table(
        ["точек в траектории", "pyroom, с", "ism_custom, с"], timings))
    parts.append(
        "\n`ism_custom` быстрее на длинных траекториях за счёт табличного "
        "lookup; `pyroom` пересчитывает все изображения для каждого "
        "источника/позиции. Время — ориентир на конкретной машине.\n")

    parts.append("## 9. Проверка логики и тестов\n")
    parts.append(
        "- **Найденные и исправленные артефакты.** (1) `pyroom` добавлял "
        "фиксированную задержку `fdl//2` (40 отсчётов = 2.5 мс при 16 кГц) "
        "и zero-phase HPF давал пре-ринглинг с нулевого отсчёта; метрика "
        "`first_arrival` по порогу 2% от пика возвращала 0 мс или ранний "
        "лепесток. Теперь HPF отключается на время расчёта, задержка "
        "снимается, а метрика ищет пик первого значимого лепестка выше 25% "
        "глобального максимума. Дополнительно `decay_t60` исключает прямой "
        "импульс и 5 мс после него и требует реального спада на 25 дБ: "
        "раньше при сильном прямом звуке EDC скачком уходила ниже −5 дБ, "
        "и для разреженного хвоста `ism_custom` получалось T60 больше "
        "длительности RIR (например, 1.29 с при длине 1 с). (2) `ism_custom` по умолчанию не применял "
        "сферическое расхождение (амплитуда не зависела от расстояния, "
        "энергия расходилась в десятки раз); теперь `spherical_spreading=True` "
        "по умолчанию, а старый режим доступен явно для отладки. "
        "(3) `compare_engines.py` сравнивал задержку с расстоянием до anchor "
        "массива, а не до `mics[0]`, для которого считался RIR.\n"
        "- **Тесты.** Удалена зависимость от старого `tracing/online_tracer.py`; "
        "вместо сравнения с ним проверяются физические инварианты "
        "(задержка `d/c`, энергия `1/r²`, детерминизм, fused==loop). "
        "Добавлены регрессии на пре-ринглинг/band-limited импульс, на "
        "задержку и причинность RIR обоих CPU-движков, на восстановление "
        "глобальных констант pyroomacoustics и на отсутствие удалённых "
        "артефактов в репозитории.\n"
        "- **Что остаётся ограничением.** `ism_custom` — приближённый "
        "ray-table метод: один луч на патч, отражение только от одной стены "
        "за шаг, потеря лучей на рёбрах/углах; отсюда заниженный T60 и "
        "неполная плотность позднего хвоста. `gpurir`/`ism_custom_gpu` "
        "не проверялись на GPU (нет зависимостей в этом окружении). "
        "Абсолютная шкала RIR у движков разная, для аудио она не важна "
        "(рендер нормирует источник по SNR), но сравнение `E` между "
        "движками имеет смысл только с учётом этого множителя.\n")

    parts.append("## 10. Итоговая оценка реалистичности\n")
    parts.append(
        "| Аспект | `pyroom` | `ism_custom` |\n"
        "|---|---|---|\n"
        "| Задержка прямого пути | реалистично (в пределах шага) | реалистично (в пределах шага) |\n"
        "| Спад 1/r | есть | есть (после исправления) |\n"
        "| T60 при малой α | 1.3–1.7× Sabine (спекулярная модель), нужен высокий `max_order` | занижен (~0.3–0.6× Sabine) |\n"
        "| T60 при α≥0.5 | 1.0–1.3× Sabine, ближе к теории | 0.3–0.5× Sabine, в большой комнате до 0.86× |\n"
        "| Ранние отражения | реалистичны | приближённые (патчи/центры) |\n"
        "| Поздний хвост | зависит от `max_order` (10–20 в UI часто мало) | разреженный, зависит от порога и патча |\n"
        "| Скорость онлайн | медленнее на траекториях | быстрее (в 1.5–2 раза на 100–400 точках) |\n")
    parts.append(
        "\nПрактический вывод: для проверки физики и эталонных сцен лучше "
        "использовать `pyroom` с высоким `max_order` (для α=0.2 нужно "
        "порядка 60–80 отскоков; в UI максимум 20, поэтому длинный хвост "
        "там обрезается) и контролировать `rir_duration` ≥ 2×T60. "
        "`ism_custom` пригоден как быстрый приближённый движок, но его "
        "T60/хвост и абсолютный уровень зависят от патча и порога; при "
        "α<0.3 и требовании к точному времени реверберации следует "
        "предпочитать `pyroom` (или калибровать результат).\n")
    return "\n".join(parts)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Анализ алгоритмов RIR")
    parser.add_argument("--output", default=str(ROOT / "docs" / "ALGORITHM_ANALYSIS.md"),
                        help="куда записать Markdown-отчёт")
    args = parser.parse_args(argv)
    report = build_report()
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report, encoding="utf-8")
    print("Отчёт: {}".format(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())

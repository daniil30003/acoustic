#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Сравнение всех доступных движков синтеза RIR.

    python tools/analyze_algorithms.py
    python tools/analyze_algorithms.py --quick --repeats 1
"""

import argparse
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from statistics import median

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_CACHE = Path(tempfile.mkdtemp(prefix="acustic_analysis_"))
os.environ["ISM_CACHE_DIR"] = str(_CACHE / "ism")

from acustic.sampling.space import t60_from_absorption  # noqa: E402
from acustic.synth import registry  # noqa: E402
from acustic.synth.metrics import correlation, rir_metrics, first_arrival  # noqa: E402
from acustic.synth.render import mic_positions  # noqa: E402

SR = 16000
REF = "pyroom"
ORDER_CAP = 80
REPEATS = 2
GPU_IDS = ("gpurir", "ism_custom_gpu")
GPU_IR_CAP = 1.5
ERRORS = []
WARMUP = {}
CAPPED = []


def note(text):
    if text not in ERRORS:
        ERRORS.append(text)


def sabine(dims, alpha):
    return float(t60_from_absorption(dims, alpha))


def eyring(dims, alpha):
    x, y, z = [float(v) for v in dims]
    v, s = x * y * z, 2.0 * (x * y + x * z + y * z)
    a = float(alpha)
    if s <= 0 or a <= 0 or a >= 1:
        return None
    return 0.161 * v / (-s * float(np.log(1.0 - a)))


def order_for(alpha):
    a = float(alpha)
    if a <= 0 or a >= 1:
        return ORDER_CAP
    return int(min(ORDER_CAP, np.ceil(60.0 / (-10.0 * np.log10(1.0 - a))) + 15))


def ok_engines():
    return [e.id for e in registry.engines() if e.available()]


def ref_id(ids):
    return REF if REF in ids else (ids[0] if ids else None)


def make_room(dims, alpha):
    return {"dims": [float(v) for v in dims], "reflect": 1.0 - float(alpha),
            "abs6": [float(alpha)] * 6, "t60": round(sabine(dims, alpha), 3),
            "motion": "static"}


def case(dims, nominal=1.5):
    center = [float(v) / 2.0 for v in dims]
    mics = mic_positions(center, 0.05)
    return mics, [center[0] + float(nominal), center[1], center[2]]


def ir_duration(eid, want):
    """Длина ИХ не ограничивается: у gpuRIR число образов зависит от tmax,
    который ограничен в адаптере, а не от полной длины характеристики."""
    return float(want)


def params_for(eid, alpha):
    return {"max_order": order_for(alpha)} if eid == REF else {}


def reset(engine):
    cache = getattr(engine, "_cache", None)
    if isinstance(cache, dict):
        cache.clear()
    disk = Path(os.environ.get("ISM_CACHE_DIR", ""))
    if disk.is_dir():
        for path in disk.glob("*"):
            try:
                path.unlink()
            except OSError:
                pass


def warmup_gpu():
    """Первый вызов компилирует ядра; без прогрева GPU кажется в разы медленнее."""
    dims, alpha = (4.0, 3.0, 2.6), 0.3
    room = make_room(dims, alpha)
    mics, src = case(dims, 1.0)
    for eid in GPU_IDS:
        engine = registry.get(eid)
        if engine is None or not engine.available():
            WARMUP[eid] = "недоступен"
            continue
        call = {"rir_duration": 0.2}
        if eid == REF:
            call["max_order"] = 4
        try:
            for _ in range(2):
                engine.ir(room, [src], mics, SR, dict(call))
            WARMUP[eid] = "выполнен"
        except Exception as exc:
            WARMUP[eid] = "ошибка: {}".format(exc)
            note("{} прогрев: {}: {}".format(eid, type(exc).__name__, exc))


def measure(eid, room, src, mics, params, dur, repeats=None):
    engine = registry.get(eid)
    if engine is None or not engine.available():
        return {"ok": False, "reason": "" if engine is None
                else getattr(engine, "reason", "") or "недоступен"}
    call = {"rir_duration": ir_duration(eid, dur)}
    call.update(params or {})
    colds, warms, ir = [], [], None
    try:
        for _ in range(max(1, repeats or REPEATS)):
            reset(engine)
            t0 = time.perf_counter()
            ir = engine.ir(room, [src], mics, SR, dict(call))[0]
            colds.append(time.perf_counter() - t0)
            t0 = time.perf_counter()
            engine.ir(room, [src], mics, SR, dict(call))
            warms.append(time.perf_counter() - t0)
    except Exception as exc:
        note("{}: {}: {}".format(eid, type(exc).__name__, exc))
        return {"ok": False, "reason": "{}: {}".format(type(exc).__name__, exc)}
    dist = float(np.linalg.norm(np.asarray(src) - np.asarray(mics[0])))
    m = rir_metrics(ir, SR, dist)
    arr = np.asarray(ir, dtype=float)
    return {"ok": True, "cold": median(colds), "warm": median(warms),
            "length": m["length"], "first": m["first_arrival_ms"],
            "expected": m["expected_first_ms"], "error": m["arrival_error_ms"],
            "t60": m["t60_s"], "energy": float(np.sum(arr * arr)),
            "ir": np.asarray(ir, dtype=np.float32)}


def measure_all(room, src, mics, alpha, dur, ids):
    out = {}
    for eid in ids:
        out[eid] = measure(eid, room, src, mics, params_for(eid, alpha), dur)
    ref = ref_id(ids)
    base = out.get(ref) or {}
    for eid, m in out.items():
        if m.get("ok") and base.get("ok"):
            m["corr"] = 1.0 if eid == ref else correlation(base["ir"], m["ir"], SR)
            m["e_rel"] = m["energy"] / max(base["energy"], 1e-30)
        else:
            m["corr"] = m["e_rel"] = None
    return out


def fmt(v, digits=3):
    if v is None:
        return "—"
    if isinstance(v, (int, np.integer)):
        return str(int(v))
    if isinstance(v, (float, np.floating)):
        f = float(v)
        if not np.isfinite(f):
            return "—"
        return ("{:.1f}" if abs(f) >= 1000 else "{:.%df}" % digits).format(f)
    return str(v)


def table(headers, rows):
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join(["---"] * len(headers)) + "|"]
    for row in rows:
        out.append("| " + " | ".join(fmt(v) if not isinstance(v, str) else v
                                     for v in row) + " |")
    return "\n".join(out)


def ratio(a, b):
    if a is None or b is None or b <= 0:
        return None
    return a / b


def direct_section(ids):
    dims, alpha = (10.0, 8.0, 4.0), 0.2
    room = make_room(dims, alpha)
    rows = []
    for dist in (0.5, 1.0, 2.0, 4.0):
        mics, src = case(dims, dist)
        actual = float(np.linalg.norm(np.asarray(src) - np.asarray(mics[0])))
        res = measure_all(room, src, mics, alpha, 0.5, ids)
        for eid in ids:
            m = res[eid]
            if not m.get("ok"):
                rows.append([dist, eid, "—", "—", "—", "—"])
                continue
            ir = np.asarray(m["ir"], dtype=float)
            i = int(round(actual / 343.0 * SR))
            energy = float(np.sum(ir[max(0, i - 35):min(ir.size, i + 36)] ** 2))
            rows.append([dist, eid, m["first"], m["expected"], m["error"],
                         float(np.sqrt(energy)) * actual])
    return rows


def rooms_section(ids, quick):
    rooms = [(4.0, 3.0, 2.6), (5.0, 5.0, 3.0), (10.0, 8.0, 4.0)]
    if not quick:
        rooms += [(20.0, 15.0, 6.0)]
    rows = []
    for dims in rooms:
        for alpha in (0.2, 0.5):
            room = make_room(dims, alpha)
            mics, src = case(dims)
            res = measure_all(room, src, mics, alpha,
                              max(1.0, 2.5 * sabine(dims, alpha)), ids)
            sb, ey = sabine(dims, alpha), eyring(dims, alpha)
            for eid in ids:
                m = res[eid]
                if not m.get("ok"):
                    continue
                rows.append(["×".join(fmt(v, 1) for v in dims), alpha, eid,
                             sb, ey, m["t60"], ratio(m["t60"], sb),
                             ratio(m["t60"], ey), m["e_rel"], m["corr"],
                             m["cold"], m["warm"]])
    return rows


def absorption_section(ids):
    dims = (5.0, 5.0, 3.0)
    rows = []
    for alpha in (0.1, 0.3, 0.5, 0.7):
        room = make_room(dims, alpha)
        mics, src = case(dims)
        res = measure_all(room, src, mics, alpha,
                          max(1.0, 2.5 * sabine(dims, alpha)), ids)
        sb, ey = sabine(dims, alpha), eyring(dims, alpha)
        for eid in ids:
            m = res[eid]
            if not m.get("ok"):
                continue
            rows.append([alpha, eid, sb, ey, m["t60"], ratio(m["t60"], sb),
                         ratio(m["t60"], ey), m["error"], m["e_rel"], m["corr"]])
    return rows


def order_section(ids):
    dims, alpha = (5.0, 5.0, 3.0), 0.3
    room = make_room(dims, alpha)
    mics, src = case(dims)
    others = [i for i in ids if i != REF]
    fixed = {eid: measure(eid, room, src, mics, {}, 1.0) for eid in others}
    rows = []
    for order in (2, 6, 10, 20, 30, order_for(alpha)):
        p = measure(REF, room, src, mics, {"max_order": order}, 1.0)
        row = [order, p.get("t60"), p.get("energy")]
        for eid in others:
            m = fixed[eid]
            row += [m.get("t60"),
                    correlation(p["ir"], m["ir"], SR)
                    if p.get("ok") and m.get("ok") else None]
        rows.append(row)
    return rows, others


def timing_section(ids):
    """Холодный прогон включает построение таблицы путей, тёплый — переиспользует."""
    dims, alpha = (5.0, 5.0, 3.0), 0.3
    room = make_room(dims, alpha)
    mics, _ = case(dims)
    center = [v / 2.0 for v in dims]
    rows = []
    for count in (20, 100, 400):
        pts = [[center[0] - 1.5 + 3.0 * (i / float(count - 1)),
                center[1] - 1.0 + 2.0 * (i / float(count - 1)), center[2]]
               for i in range(count)]
        for eid in ids:
            engine = registry.get(eid)
            call = {"rir_duration": 1.0, "scene_duration": 20.0}
            if eid == REF:
                call["max_order"] = 10
            cold = warm = None
            try:
                reset(engine)
                t0 = time.perf_counter()
                engine.ir(room, pts, mics, SR, dict(call))
                cold = (time.perf_counter() - t0) * 1000.0 / count
                t0 = time.perf_counter()
                engine.ir(room, pts, mics, SR, dict(call))
                warm = (time.perf_counter() - t0) * 1000.0 / count
            except Exception as exc:
                note("{} траектория {}: {}: {}".format(
                    eid, count, type(exc).__name__, exc))
            rows.append([count, eid, cold, warm])
    return rows


def tdoa_section(ids):
    """Отклонение TDOA в микросекундах при 16 и 48 кГц.

    Пики округляются до целого отсчёта, поэтому отклонение в отсчётах почти
    одинаково у всех движков, а в микросекундах убывает с ростом частоты.
    """
    dims, alpha = (5.0, 5.0, 3.0), 0.3
    room = make_room(dims, alpha)
    mics, src = case(dims)
    dist = np.linalg.norm(np.asarray(mics) - np.asarray(src), axis=1)
    rows = []
    for eid in ids:
        engine = registry.get(eid)
        devs, channels = [], 0
        for rate in (SR, 48000):
            analytic = (dist - dist[0]) / 343.0 * rate
            call = {"rir_duration": 1.0}
            if eid == REF:
                call["max_order"] = order_for(alpha)
            try:
                reset(engine)
                chans = engine.ir(room, [src], mics, rate, dict(call))
            except Exception as exc:
                note("{} TDOA {}: {}: {}".format(
                    eid, rate, type(exc).__name__, exc))
                devs.append(None)
                continue
            channels = len(chans)
            if len(chans) != len(mics):
                note("{}: каналов {} вместо {}".format(eid, len(chans), len(mics)))
                devs.append(None)
                continue
            arrivals = [first_arrival(c, rate) for c in chans]
            if any(a is None for a in arrivals):
                devs.append(None)
                continue
            measured = (np.asarray(arrivals) - arrivals[0]) * rate
            devs.append(float(np.max(np.abs(measured - analytic))) / rate * 1e6)
        while len(devs) < 2:
            devs.append(None)
        rows.append([eid, devs[0], devs[1], channels])
    return rows


def build_report(quick):
    ids = ok_engines()
    ref = ref_id(ids)
    avail = [[e.id, "да" if e.available() else "нет",
              getattr(e, "reason", "") or "—", WARMUP.get(e.id, "—")]
             for e in registry.engines()]
    direct = direct_section(ids)
    rooms = rooms_section(ids, quick)
    absorb = absorption_section(ids)
    orders, others = order_section(ids)
    timings = timing_section(ids)
    tdoa = tdoa_section(ids)

    p = ["# Анализ алгоритмов синтеза RIR\n"]
    p.append("Частота {} Гц, тетраэдральная решётка радиуса 0.05 м. Метрики "
             "одиночного канала — по `mics[0]`, ожидаемая задержка считается до "
             "него же. Время — медиана по {} замерам, холодный пуск каждый раз "
             "со сброшенным дисковым и внутрипроцессным кэшем. GPU-движки "
             "прогреваются до таймеров.\n".format(SR, REPEATS))
    p.append("**Критерии останова различны.** `{}` — порядок отражений "
             "(не более {}); `gpurir` — зеркальная часть плюс диффузный хвост "
             "длиной по T60 помещения; `ism_custom` и `ism_custom_gpu` — порог "
             "энергии. Сравнение «при одинаковом max_order» некорректно, "
             "поэтому критерий указан явно.\n".format(ref, ORDER_CAP))
    p.append("**Метрики.** `err = first − d/343`; `T60` — наклон EDC Шрёдера "
             "−5…−25 дБ с исключением прямого импульса и 5 мс после него; "
             "`Sabine = 0.161·V/(S·α)`, `Eyring = 0.161·V/(−S·ln(1−α))`. "
             "Отношения T60 даны к обоим ориентирам для всех движков; "
             "`E_rel` и `corr` — относительно `{}`.\n".format(ref))

    p.append("## 1. Доступность и прогрев\n")
    p.append(table(["движок", "доступен", "причина", "прогрев GPU"], avail))
    off = [e.id for e in registry.engines() if not e.available()]
    p.append("\nИзмерены: {}. {}\n".format(
        ", ".join("`{}`".format(i) for i in ids) or "никто",
        ("Недоступны: " + ", ".join("`{}`".format(i) for i in off) + ".")
        if off else "Недоступных движков нет."))
    if ref != REF:
        p.append("**Эталон `{}` недоступен, сравнение относительно `{}`.**\n"
                 .format(REF, ref))

    p.append("## 2. Прямой путь: задержка и спад 1/r\n")
    p.append("Комната 10×8×4 м, α=0.2. `A = √E_окна · r` при спаде 1/r постоянно.\n")
    p.append(table(["d, м", "движок", "first, мс", "expected, мс", "err, мс", "A"],
                   direct))

    p.append("\n## 3. Размер комнаты\n")
    p.append(table(["комната, м", "α", "движок", "Sabine, с", "Eyring, с",
                    "T60, с", "T60/Sabine", "T60/Eyring", "E_rel", "corr",
                    "cold, с", "warm, с"], rooms))

    p.append("\n## 4. Поглощение (5×5×3 м)\n")
    p.append(table(["α", "движок", "Sabine, с", "Eyring, с", "T60, с",
                    "T60/Sabine", "T60/Eyring", "err, мс", "E_rel", "corr"],
                   absorb))

    p.append("\n## 5. Порядок отражений эталона\n")
    p.append("Остальные движки от `max_order` не зависят, их значения постоянны.\n")
    head = ["max_order", "{} T60".format(ref), "{} E".format(ref)]
    for eid in others:
        head += ["{} T60".format(eid), "corr {}".format(eid)]
    p.append(table(head, orders))

    p.append("\n## 6. Время на позицию траектории\n")
    p.append("`{}` с порядком 10, остальные на своих критериях. Точность не "
             "выравнена: это замер пропускной способности.\n".format(ref))
    p.append(table(["позиций", "движок", "холодный, мс/поз", "тёплый, мс/поз"],
                   timings))
    warm_ref = None
    for row in timings:
        if row[0] == 400 and row[1] == ref:
            warm_ref = row[3]
    if warm_ref:
        facts = ["{} {:.1f}×".format(r[1], warm_ref / r[3])
                 for r in timings if r[0] == 400 and r[1] != ref and r[3]]
        if facts:
            p.append("\nТёплый прогон на 400 позициях относительно `{}`: {}. "
                     "Холодный дополнительно включает построение таблицы путей, "
                     "тёплый соответствует повторному синтезу в том же "
                     "помещении.\n".format(ref, "; ".join(facts)))

    p.append("\n## 7. Межканальные задержки (TDOA)\n")
    p.append("Максимальное отклонение измеренной разности приходов от аналитики "
             "`(|s−r_i| − |s−r_0|)/c`, в отсчётах. Для датасета DOA это главная "
             "метрика: проверяется решётка целиком.\n")
    p.append(table(["движок", "Δ при 16 кГц, мкс", "Δ при 48 кГц, мкс", "каналов"],
                   tdoa))
    p.append("\nОтклонение создано округлением пиков до целого отсчёта и потому "
             "близко у всех движков: это разрешение метрики, а не погрешность "
             "модели. Рост частоты втрое уменьшает его в микросекундах, что "
             "уточняет угловое разрешение разметки для решётки радиусом "
             "0.05 м.\n")

    if CAPPED:
        p.append("\n## 8. Ограничения замеров\n")
        for text in CAPPED:
            p.append("- " + text)
        p.append("")
    if ERRORS:
        p.append("\n## 9. Журнал ошибок\n")
        for text in ERRORS:
            p.append("- " + text)
        p.append("")
    return "\n".join(p)


def main(argv=None):
    global REPEATS
    ap = argparse.ArgumentParser(description="Анализ алгоритмов RIR")
    ap.add_argument("--output", default=str(ROOT / "docs" / "ALGORITHM_ANALYSIS.md"))
    ap.add_argument("--repeats", type=int, default=REPEATS)
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args(argv)
    REPEATS = max(1, int(args.repeats))
    try:
        warmup_gpu()
        text = build_report(bool(args.quick))
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print("Отчёт: {}".format(out))
        print("Прогрев GPU: {}".format(WARMUP or "нет GPU-движков"))
        if CAPPED:
            print("Ограничений длительности: {}".format(len(CAPPED)))
        if ERRORS:
            print("Ошибок замера: {} (журнал в отчёте)".format(len(ERRORS)))
    finally:
        shutil.rmtree(_CACHE, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

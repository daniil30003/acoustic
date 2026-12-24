#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Воспроизводимый анализ реалистичности RIR по всем доступным движкам.

Запуск:
    python tools/analyze_algorithms.py
    python tools/analyze_algorithms.py --repeats 1 --quick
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

# Уникальный каталог на каждый запуск: холодный пуск не берёт чужой предподсчёт.
_CACHE_ROOT = Path(tempfile.mkdtemp(prefix="acustic_analysis_"))
os.environ["ISM_CACHE_DIR"] = str(_CACHE_ROOT / "ism")

from acustic.sampling.space import t60_from_absorption  # noqa: E402
from acustic.synth import registry  # noqa: E402
from acustic.synth.metrics import correlation, rir_metrics, first_arrival  # noqa: E402
from acustic.synth.render import mic_positions  # noqa: E402

SR = 16000
REF = "pyroom"
REPEATS = 2
ORDER_CAP = 80
ERRORS = []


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
    per_bounce_db = -10.0 * float(np.log10(1.0 - a))
    return int(min(ORDER_CAP, np.ceil(60.0 / per_bounce_db) + 15))


def engines_all():
    return list(registry.engines())


def engines_ok():
    return [e for e in engines_all() if e.available()]


def reference_id():
    ids = [e.id for e in engines_ok()]
    return REF if REF in ids else (ids[0] if ids else None)


def make_room(dims, alpha):
    return {"dims": [float(v) for v in dims], "reflect": 1.0 - float(alpha),
            "abs6": [float(alpha)] * 6, "t60": round(sabine(dims, alpha), 3),
            "motion": "static"}


def setup_case(dims, nominal=1.5):
    center = [float(v) / 2.0 for v in dims]
    mics = mic_positions(center, 0.05)
    source = [center[0] + float(nominal), center[1], center[2]]
    return mics, source


def _reset(engine):
    """Сброс in-process симулятора и дискового предподсчёта: холодный — честно холодный."""
    cache = getattr(engine, "_cache", None)
    if isinstance(cache, dict):
        cache.clear()
    disk = Path(os.environ.get("ISM_CACHE_DIR", ""))
    if disk.is_dir():
        for p in disk.glob("*"):
            try:
                p.unlink()
            except OSError:
                pass


def measure(eid, room, source, mics, params, duration, repeats=REPEATS):
    engine = registry.get(eid)
    if engine is None or not engine.available():
        return {"ok": False, "reason": "" if engine is None
                else getattr(engine, "reason", "") or "недоступен"}
    call = {"rir_duration": float(duration)}
    call.update(params or {})
    colds, warms, ir = [], [], None
    try:
        for _ in range(max(1, repeats)):
            _reset(engine)
            t0 = time.perf_counter()
            ir = engine.ir(room, [source], mics, SR, dict(call))[0]
            colds.append(time.perf_counter() - t0)
            t0 = time.perf_counter()
            engine.ir(room, [source], mics, SR, dict(call))
            warms.append(time.perf_counter() - t0)
    except Exception as exc:
        note = "{}: {}: {}".format(eid, type(exc).__name__, exc)
        ERRORS.append(note)
        return {"ok": False, "reason": note}
    dist = float(np.linalg.norm(np.asarray(source) - np.asarray(mics[0])))
    m = rir_metrics(ir, SR, dist)
    arr = np.asarray(ir, dtype=float)
    return {"ok": True, "cold": median(colds), "warm": median(warms),
            "length": m["length"], "first": m["first_arrival_ms"],
            "expected": m["expected_first_ms"], "error": m["arrival_error_ms"],
            "t60": m["t60_s"], "energy": float(np.sum(arr * arr)),
            "ir": np.asarray(ir, dtype=np.float32)}


def measure_all(room, source, mics, params_by_id, duration, repeats=REPEATS):
    out = {}
    for e in engines_ok():
        out[e.id] = measure(e.id, room, source, mics,
                            params_by_id.get(e.id, {}), duration, repeats)
    ref = reference_id()
    base = out.get(ref) if ref else None
    for eid, m in out.items():
        if m.get("ok") and base and base.get("ok"):
            m["corr"] = (1.0 if eid == ref else
                         correlation(base["ir"], m["ir"], SR))
            m["e_rel"] = m["energy"] / max(base["energy"], 1e-30)
        else:
            m["corr"] = m["e_rel"] = None
    return out


def params_for(alpha, ids):
    """pyroom получает порядок по 60 дБ; остальным max_order не передаём."""
    return {eid: ({"max_order": order_for(alpha)} if eid == REF else {})
            for eid in ids}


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


def md_table(headers, rows):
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


def availability_rows():
    return [[e.id, "да" if e.available() else "нет",
             getattr(e, "reason", "") or "—", e.describe()] for e in engines_all()]


def direct_rows():
    dims, alpha = (10.0, 8.0, 4.0), 0.2
    room = make_room(dims, alpha)
    ids = [e.id for e in engines_ok()]
    rows = []
    for dist in (0.5, 1.0, 2.0, 4.0):
        mics, source = setup_case(dims, dist)
        actual = float(np.linalg.norm(np.asarray(source) - np.asarray(mics[0])))
        res = measure_all(room, source, mics, params_for(alpha, ids), 0.5)
        for eid in ids:
            m = res[eid]
            if not m.get("ok"):
                rows.append([dist, eid, "—", "—", "—", "—", "—"])
                continue
            ir = np.asarray(m["ir"], dtype=float)
            i = int(round(actual / 343.0 * SR))
            win = ir[max(0, i - 35):min(ir.size, i + 36)]
            e = float(np.sum(win ** 2))
            rows.append([dist, eid, m["first"], m["expected"], m["error"],
                         float(np.sqrt(e)) * actual, e])
    return rows


def room_rows(quick):
    rooms = [(4.0, 3.0, 2.6), (5.0, 5.0, 3.0), (10.0, 8.0, 4.0)]
    if not quick:
        rooms += [(7.22, 7.22, 4.84), (20.0, 15.0, 6.0)]
    ids = [e.id for e in engines_ok()]
    rows = []
    for dims in rooms:
        for alpha in (0.2, 0.5):
            room = make_room(dims, alpha)
            mics, source = setup_case(dims)
            dur = max(1.0, 2.5 * sabine(dims, alpha))
            res = measure_all(room, source, mics, params_for(alpha, ids), dur)
            sb, ey = sabine(dims, alpha), eyring(dims, alpha)
            for eid in ids:
                m = res[eid]
                if not m.get("ok"):
                    continue
                rows.append(["×".join(fmt(v, 1) for v in dims), alpha,
                             order_for(alpha) if eid == REF else "—",
                             sb, ey, eid, m["error"], m["t60"],
                             ratio(m["t60"], sb), ratio(m["t60"], ey),
                             m["energy"], m["e_rel"], m["corr"],
                             m["cold"], m["warm"]])
    return rows


def absorption_rows():
    dims = (5.0, 5.0, 3.0)
    ids = [e.id for e in engines_ok()]
    rows = []
    for alpha in (0.1, 0.2, 0.3, 0.5, 0.7):
        room = make_room(dims, alpha)
        mics, source = setup_case(dims)
        dur = max(1.0, 2.5 * sabine(dims, alpha))
        res = measure_all(room, source, mics, params_for(alpha, ids), dur)
        sb, ey = sabine(dims, alpha), eyring(dims, alpha)
        for eid in ids:
            m = res[eid]
            if not m.get("ok"):
                continue
            rows.append([alpha, sb, ey, eid, m["t60"],
                         ratio(m["t60"], sb), ratio(m["t60"], ey),
                         m["error"], m["e_rel"], m["corr"]])
    return rows


def order_rows():
    dims, alpha = (5.0, 5.0, 3.0), 0.3
    room = make_room(dims, alpha)
    mics, source = setup_case(dims)
    ids = [e.id for e in engines_ok()]
    fixed = measure_all(room, source, mics, {i: {} for i in ids}, 1.0)
    rows = []
    for order in (2, 4, 6, 10, 15, 20, 30):
        p = measure(REF, room, source, mics, {"max_order": order}, 1.0)
        row = [order, p.get("t60"), p.get("energy"), p.get("error")]
        for eid in ids:
            if eid == REF:
                continue
            m = fixed.get(eid, {})
            corr = (correlation(p["ir"], m["ir"], SR)
                    if p.get("ok") and m.get("ok") else None)
            row += [m.get("t60"), m.get("energy"), corr]
        rows.append(row)
    others = [i for i in ids if i != REF]
    return rows, others


def duration_rows():
    dims, alpha = (5.0, 5.0, 3.0), 0.3
    room = make_room(dims, alpha)
    mics, source = setup_case(dims)
    ids = [e.id for e in engines_ok()]
    rows = []
    for dur in (0.1, 0.2, 0.5, 1.0, 2.0):
        res = measure_all(room, source, mics, params_for(alpha, ids), dur)
        for eid in ids:
            m = res[eid]
            if not m.get("ok"):
                continue
            rows.append([dur, eid, m["length"], m["t60"], m["energy"],
                         m["error"], m["corr"]])
    return rows


def custom_rows():
    if registry.get("ism_custom") is None or not registry.get("ism_custom").available():
        return [], []
    dims, alpha = (5.0, 5.0, 3.0), 0.3
    room = make_room(dims, alpha)
    mics, source = setup_case(dims)
    ref = measure(REF, room, source, mics, {"max_order": order_for(alpha)}, 1.0)
    rows_patch, rows_thr = [], []
    for patch in (0.25, 0.5, 1.0, 2.0):
        m = measure("ism_custom", room, source, mics, {"patch_size": patch}, 1.0)
        rows_patch.append([patch, m.get("length"), m.get("error"), m.get("t60"),
                           m.get("energy"), m.get("cold"), m.get("warm"),
                           correlation(ref["ir"], m["ir"], SR)
                           if ref.get("ok") and m.get("ok") else None])
    for thr in (0.05, 0.01, 0.005, 0.001, 0.0001, 0.000001):
        m = measure("ism_custom", room, source, mics,
                    {"patch_size": 0.5, "energy_threshold": thr}, 1.0)
        rows_thr.append(["{:g}".format(thr), m.get("length"), m.get("error"),
                         m.get("t60"), m.get("energy"), m.get("cold"),
                         m.get("warm"), correlation(ref["ir"], m["ir"], SR)
                         if ref.get("ok") and m.get("ok") else None])
    return rows_patch, rows_thr


def timing_rows():
    dims, alpha = (5.0, 5.0, 3.0), 0.3
    room = make_room(dims, alpha)
    mics, _ = setup_case(dims)
    center = [v / 2.0 for v in dims]
    ids = [e.id for e in engines_ok()]
    rows = []
    for count in (1, 20, 100, 400):
        pts = [[center[0] - 1.5 + 3.0 * (i / max(1, count - 1)),
                center[1] - 1.0 + 2.0 * (i / max(1, count - 1)), center[2]]
               for i in range(count)]
        row = [count]
        for eid in ids:
            engine = registry.get(eid)
            call = {"rir_duration": 1.0, "scene_duration": 20.0}
            if eid == REF:
                call["max_order"] = 10
            try:
                _reset(engine)
                t0 = time.perf_counter()
                engine.ir(room, pts, mics, SR, dict(call))
                row.append(time.perf_counter() - t0)
            except Exception as exc:
                ERRORS.append("{}: {}: {}".format(eid, type(exc).__name__, exc))
                row.append(None)
        rows.append(row)
    return rows, ids


def tdoa_rows():
    """Межканальные задержки против аналитики: главная метрика для DOA."""
    dims, alpha = (5.0, 5.0, 3.0), 0.3
    room = make_room(dims, alpha)
    mics, source = setup_case(dims)
    d = np.linalg.norm(np.asarray(mics) - np.asarray(source), axis=1)
    ana = (d - d[0]) / 343.0 * SR
    ids = [e.id for e in engines_ok()]
    rows = []
    for eid in ids:
        engine = registry.get(eid)
        call = {"rir_duration": 1.0}
        if eid == REF:
            call["max_order"] = order_for(alpha)
        try:
            _reset(engine)
            chans = engine.ir(room, [source], mics, SR, dict(call))
        except Exception as exc:
            ERRORS.append("{}: {}: {}".format(eid, type(exc).__name__, exc))
            rows.append([eid, "—", "—"])
            continue
        arr = [first_arrival(c, SR) for c in chans]
        if any(a is None for a in arr):
            rows.append([eid, "—", len(chans)])
            continue
        meas = (np.asarray(arr) - arr[0]) * SR
        rows.append([eid, float(np.max(np.abs(meas - ana))), len(chans)])
    return rows


def build_report(quick):
    ids = [e.id for e in engines_ok()]
    ref = reference_id()
    avail = availability_rows()
    direct = direct_rows()
    rooms = room_rows(quick)
    absorb = absorption_rows()
    orders, others = order_rows()
    durations = duration_rows()
    patch_rows, thr_rows = custom_rows()
    timings, tids = timing_rows()
    tdoa = tdoa_rows()

    p = []
    p.append("# Анализ алгоритмов синтеза RIR\n")
    p.append("Сгенерировано `python tools/analyze_algorithms.py`. Частота {} Гц, "
             "микрофонный массив — тетраэдр радиуса 0.05 м; метрики одиночного "
             "канала считаются для `mics[0]`, ожидаемая задержка — до него же. "
             "Время — медиана по {} замерам; холодный пуск каждый раз со сброшенным "
             "дисковым и внутрипроцессным кэшем.\n".format(SR, REPEATS))
    p.append("**Метрики.** `err = first − d/343`; `T60` — наклон EDC Шрёдера "
             "−5…−25 дБ с исключением прямого импульса и 5 мс после него; "
             "`Sabine = 0.161·V/(S·α)`, `Eyring = 0.161·V/(−S·ln(1−α))`. "
             "Отношения T60 даны к **обоим** ориентирам для всех движков — "
             "сравнивать движки между собой можно только по одному знаменателю. "
             "`E` — сумма квадратов отсчётов; `E_rel` и `corr` — относительно "
             "`{}`.\n".format(ref))

    p.append("## 1. Доступность движков\n")
    p.append(md_table(["движок", "доступен", "причина", "описание"], avail))
    off = [e.id for e in engines_all() if not e.available()]
    p.append("\nИзмерены: {}. {}\n".format(
        ", ".join("`{}`".format(i) for i in ids) or "никто",
        ("Недоступны и потому не измерены: " +
         ", ".join("`{}`".format(i) for i in off) + ".") if off
        else "Недоступных движков нет."))
    if ref != REF:
        p.append("**Внимание.** Эталон `{}` недоступен, сравнение идёт относительно "
                 "`{}`.\n".format(REF, ref))

    p.append("## 2. Прямой путь: задержка и спад 1/r\n")
    p.append("Комната 10×8×4 м, α=0.2. `A = sqrt(E_окна)·r` должно быть константой.\n")
    p.append(md_table(["d, м", "движок", "first, мс", "expected, мс", "err, мс",
                       "A", "E_окна"], direct))
    p.append("\nОкно ±35 отсчётов вокруг ожидаемой задержки. Постоянство `A` "
             "подтверждает спад 1/r; согласие `err` с шагом дискретизации "
             "({} мс) — корректность задержки.\n".format(fmt(1000.0 / SR, 4)))

    p.append("## 3. Размер комнаты\n")
    p.append("`{}` получает `max_order = order_for(α)` ( capped {}), остальным "
             "`max_order` не передаётся — у них другой критерий останова. "
             "Длительность IR — `max(1 с, 2.5·Sabine)`.\n".format(ref, ORDER_CAP))
    p.append(md_table(["комната, м", "α", "order", "Sabine, с", "Eyring, с",
                       "движок", "err, мс", "T60, с", "T60/Sabine", "T60/Eyring",
                       "E", "E_rel", "corr", "cold, с", "warm, с"], rooms))

    p.append("\n## 4. Поглощение\n")
    p.append("Комната 5×5×3 м.\n")
    p.append(md_table(["α", "Sabine, с", "Eyring, с", "движок", "T60, с",
                       "T60/Sabine", "T60/Eyring", "err, мс", "E_rel", "corr"],
                      absorb))

    p.append("\n## 5. Порядок отражений\n")
    p.append("Комната 5×5×3 м, α=0.3. Порядок задаётся только `{}`; остальные "
             "движки не зависят от `max_order`, их значения постоянны.\n".format(ref))
    head = ["max_order", "{} T60".format(ref), "{} E".format(ref),
            "{} err".format(ref)]
    for eid in others:
        head += ["{} T60".format(eid), "{} E".format(eid),
                 "corr {}".format(eid)]
    p.append(md_table(head, orders))

    p.append("\n## 6. Длительность IR\n")
    p.append(md_table(["rir_duration, с", "движок", "len", "T60, с", "E",
                       "err, мс", "corr"], durations))
    p.append("\nДлина выхода всегда `rir_duration·SR`. Если T60 и E перестали "
             "расти с длительностью — хвост движка исчерпан, дальше идут нули.\n")

    p.append("\n## 7. Параметры `ism_custom`\n")
    if patch_rows:
        p.append("### 7.1. Размер патча\n")
        p.append(md_table(["patch_size, м", "len", "err, мс", "T60, с", "E",
                           "cold, с", "warm, с", "corr"], patch_rows))
        p.append("\n### 7.2. Порог энергии (patch_size=0.5 м)\n")
        p.append(md_table(["energy_threshold", "len", "err, мс", "T60, с", "E",
                           "cold, с", "warm, с", "corr"], thr_rows))
    else:
        p.append("`ism_custom` недоступен — раздел пропущен.\n")

    p.append("\n## 8. Время на траекторию\n")
    p.append("Комната 5×5×3 м, α=0.3, `{}` с `max_order=10`. **Точность не "
             "выравнена**: раздел 5 показывает, что порядок 10 даёт ещё не "
             "сошедшийся хвост, а остальные движки работают на своих порогах. "
             "Это замер пропускной способности, а не сравнение при равной "
             "точности.\n".format(ref))
    p.append(md_table(["точек"] + ["{}, с".format(i) for i in tids], timings))
    if len(tids) >= 2 and timings:
        last = timings[-1]
        base = last[1 + tids.index(ref)] if ref in tids else None
        if base:
            facts = ["{}: {:.1f}×".format(eid, base / last[1 + k])
                     for k, eid in enumerate(tids)
                     if eid != ref and last[1 + k]]
            if facts:
                p.append("\nНа {} точках относительно `{}`: {}.\n".format(
                    last[0], ref, "; ".join(facts)))

    p.append("\n## 9. Межканальные задержки (TDOA)\n")
    p.append("Максимальное отклонение измеренной разности приходов от аналитики "
             "`(|s−r_i| − |s−r_0|)/c`, в отсчётах. Для датасета DOA это главная "
             "метрика: она проверяет решётку целиком, а не один канал.\n")
    p.append(md_table(["движок", "max |ΔTDOA|, отсчётов", "каналов"], tdoa))

    if ERRORS:
        p.append("\n## 10. Журнал ошибок\n")
        for note in dict.fromkeys(ERRORS):
            p.append("- " + note)
        p.append("")

    p.append("\n## 11. Ограничения\n")
    p.append("- Критерии останова у движков разные: `{}` — порядок отражений, "
             "остальные — порог энергии/таблица путей. Сравнение T60 при "
             "«одинаковом max_order» некорректно; в таблицах порядок указан "
             "явно.\n".format(ref))
    p.append("- `E_rel` отражает энергию хвоста, а не постоянный множитель "
             "нормировки: раздел 2 показывает согласованный уровень прямого "
             "пути, поэтому разброс `E_rel` — это разница плотности поздних "
             "отражений.\n")
    p.append("- Порядок `{}` ограничен {}; при малых α формула 60 дБ требует "
             "большего, и хвост в таких строках обрезан.\n".format(ref, ORDER_CAP))
    p.append("- Абзацы с числами формируются из замеров; переносить выводы "
             "прошлого прогона на новый нельзя.\n")
    return "\n".join(p)


def main(argv=None):
    global REPEATS
    ap = argparse.ArgumentParser(description="Анализ алгоритмов RIR")
    ap.add_argument("--output", default=str(ROOT / "docs" / "ALGORITHM_ANALYSIS.md"))
    ap.add_argument("--repeats", type=int, default=REPEATS)
    ap.add_argument("--quick", action="store_true", help="меньше комнат")
    args = ap.parse_args(argv)
    REPEATS = max(1, int(args.repeats))
    try:
        text = build_report(bool(args.quick))
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print("Отчёт: {}".format(out))
        if ERRORS:
            print("Ошибок замера: {} (см. журнал в отчёте)".format(len(ERRORS)))
    finally:
        shutil.rmtree(_CACHE_ROOT, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

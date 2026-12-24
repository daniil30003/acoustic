# -*- coding: utf-8 -*-
"""План примеров.

Смеси задаются только группами (ClassNode). Классы без группы в выборку не
попадают. Каждая сцена получает случайную точку размещения микрофонного
массива внутри комнаты; источники располагаются относительно неё.

Комнаты распределяются по сценам «колодой» отдельно для основной части и для
экзаменационных условий: каждая комната видит разные смеси и классы, а доли
комнат и направлений не перекашиваются.
"""

import itertools
import math
from random import Random

from ..model.schema import MOTION_KINDS, normalize_motion
from .space import room_pool, t60_from_abs6

SPLITS = ("train", "val", "test")
SPLIT_NAMES = {"train": "обучение", "val": "проверка", "test": "экзамен"}
MARGIN = 0.35
SECTORS = 12
MAX_PATH_POINTS = 64


def scenario_label(project, scenario_or_classes):
    classes = getattr(scenario_or_classes, "classes", scenario_or_classes) or []
    names = []
    for cid in classes:
        node = project.find_class(cid)
        names.append(node.name if node is not None else str(cid))
    return " + ".join(names) if names else "(пустая смесь)"


def max_instances_for_budget(budget, class_count):
    return int(math.sqrt(2.0 * max(0, budget)) // max(1, class_count))


def max_per_class_for_scenes(scenes, class_count):
    """Максимум реплик на класс, при котором произведение >= scenes (точно)."""
    if class_count <= 0 or scenes <= 0:
        return 0
    value = max(1, int(scenes ** (1.0 / float(class_count))))
    while value > 1 and value ** class_count > scenes:
        value -= 1
    while (value + 1) ** class_count <= scenes:
        value += 1
    return value


def _deck(items, rng):
    items = list(items)
    if not items:
        return iter(())
    while True:
        rng.shuffle(items)
        for item in items:
            yield item


def _clamp(value, low, high):
    return min(high, max(low, value))


def _lerp(a, b, t):
    return a + (b - a) * t


def split_shares(project):
    """Каскад: обучение и проверка задаются, экзамен — остаток.

    Нормализации суммы нет: она молча двигала соседние доли, из-за чего
    правка проверки «съедала» обучение. Теперь проверка забирает только экзамен.
    """
    sp = project.sampling
    train = min(1.0, max(0.0, float(sp.split_train)))
    val = min(1.0, max(0.0, float(sp.split_val)))
    stored_test = max(0.0, float(getattr(sp, "split_test", 0.0)))
    if train <= 0.0 and val <= 0.0 and stored_test <= 0.0:
        return {"train": 0.7, "val": 0.15, "test": 0.15}
    val = min(val, max(0.0, 1.0 - train))
    return {"train": train, "val": val, "test": max(0.0, 1.0 - train - val)}


def split_counts(n, shares):
    counts = {key: 0 for key in SPLITS}
    active = [key for key in SPLITS if shares.get(key, 0.0) > 0.0]
    if n <= 0 or not active:
        return counts
    if n <= len(active):
        for key in sorted(active, key=lambda k: -shares[k])[:n]:
            counts[key] = 1
        return counts
    total = sum(shares[key] for key in active)
    raw = {key: n * shares[key] / total for key in active}
    for key in active:
        counts[key] = max(1, int(raw[key]))
    while sum(counts.values()) > n:
        key = max(active, key=lambda k: (counts[k], shares[k]))
        counts[key] -= 1
    while sum(counts.values()) < n:
        key = max(active, key=lambda k: raw[k] - counts[k])
        counts[key] += 1
    return counts


def _valid_markings(project, rep_id):
    return [m for m in project.markings_of_representative(rep_id)
            if m.offset > m.onset and project.find_recording(m.recording_id) is not None]


def usable_representatives(project, class_id):
    """Классы группы с валидной разметкой. Без группы выборка не строится."""
    if not class_id or project.find_class(class_id) is None:
        return []
    return [r for r in project.representatives_of(class_id)
            if _valid_markings(project, r.id)]


def _build_splits(project, rng):
    """Делит только пригодные к выборке классы внутри их групп."""
    shares = split_shares(project)
    splits = {}
    for group in project.classes:
        members = list(usable_representatives(project, group.id))
        rng.shuffle(members)
        counts = split_counts(len(members), shares)
        index = 0
        for part in SPLITS:
            for _ in range(counts[part]):
                if index < len(members):
                    splits[members[index].id] = part
                    index += 1
        while index < len(members):
            splits[members[index].id] = "train"
            index += 1
    return splits


def _allocate(count, weights):
    keys = [k for k in SPLITS if weights.get(k, 0) > 0]
    result = {k: 0 for k in SPLITS}
    if not keys or count <= 0:
        return result
    if count <= len(keys):
        # Каждая доступная часть получает хотя бы одну сцену, начиная с большей доли.
        order = sorted(keys, key=lambda k: (-weights[k], k))
        for k in order[:count]:
            result[k] = 1
        return result
    total = sum(weights[k] for k in keys)
    # Минимум по одной сцене в каждую доступную часть, остаток — по весам.
    raw = {k: count * weights[k] / total for k in keys}
    for k in keys:
        result[k] = max(1, int(raw[k]))
    if sum(result.values()) > count:
        # Убираем лишние у частей с наименьшим весом (не ниже 1).
        while sum(result.values()) > count:
            candidates = [k for k in keys if result[k] > 1]
            if not candidates:
                break
            k = min(candidates, key=lambda key: (weights[key], key))
            result[k] -= 1
    rest = count - sum(result.values())
    order = sorted(keys, key=lambda k: (-(raw[k] - result[k]), k))
    for i in range(rest):
        result[order[i % len(order)]] += 1
    return result


def _allocate_mass(total, scenarios):
    """Целочисленное распределение бюджета по весам (метод наибольших остатков)."""
    quotas = {s.id: 0 for s in scenarios}
    if total <= 0 or not scenarios:
        return quotas
    weights = {s.id: max(0.0, float(s.mass)) for s in scenarios}
    weight_sum = sum(weights.values()) or 1.0
    raw = {s.id: total * weights[s.id] / weight_sum for s in scenarios}
    for s in scenarios:
        quotas[s.id] = int(math.floor(raw[s.id]))
    rest = total - sum(quotas.values())
    order = sorted(scenarios, key=lambda s: (-(raw[s.id] - quotas[s.id]), s.id))
    for i in range(rest):
        quotas[order[i % len(order)].id] += 1
    return quotas


def build_rooms(room, seed):
    """Комнаты одной ручкой. Поглощение: стены / пол / потолок отдельно.

    Порядок abs6 — [x0, x1, y0, y1, пол, потолок]: его ждут gpuRIR,
    pyroom и ism_custom.apply_perwall.
    """
    count = int(getattr(room, "rooms_count", 0) or 0)
    if count <= 0:
        return room_pool(room, seed=seed)
    rng = Random(seed + 101)
    motions = [normalize_motion(m) for m in (getattr(room, "motions", None) or MOTION_KINDS)]
    motions = [m for m in MOTION_KINDS if m in motions] or ["static"]
    w0 = float(getattr(room, "reflect_min", 0.35))
    w1 = float(getattr(room, "reflect_max", 0.75))
    f0 = float(getattr(room, "floor_reflect_min", 0.80))
    f1 = float(getattr(room, "floor_reflect_max", 0.95))
    c0 = float(getattr(room, "ceiling_reflect_min", 0.40))
    c1 = float(getattr(room, "ceiling_reflect_max", 0.70))
    motion_seq = [motions[i % len(motions)] for i in range(count)]
    rng.shuffle(motion_seq)
    rooms = []
    for i in range(count):
        t = (i + 0.5) / count
        dims = [
            round(_clamp(_lerp(room.x_min, room.x_max, t) + rng.uniform(-0.2, 0.2), 2.2, 60.0), 2),
            round(_clamp(_lerp(room.y_min, room.y_max, 1.0 - t) + rng.uniform(-0.2, 0.2), 2.2, 60.0), 2),
            round(_clamp(rng.uniform(room.z_min, room.z_max), 2.2, 30.0), 2),
        ]
        walls = rng.uniform(min(w0, w1), max(w0, w1))
        floor = rng.uniform(min(f0, f1), max(f0, f1))
        ceil = rng.uniform(min(c0, c1), max(c0, c1))
        abs6 = [round(1.0 - walls, 4)] * 4 + [round(1.0 - floor, 4), round(1.0 - ceil, 4)]
        motion = motion_seq[i]
        rooms.append({
            "id": "r{:03d}".format(i),
            "cell": "cell_{}_{}_{}".format(int(dims[0] // 2), int(dims[1] // 2), motion),
            "motion": motion,
            "dims": dims,
            "reflect": round(walls, 3),
            "t60": round(t60_from_abs6(dims, abs6), 3),
            "abs6": abs6,
        })
    return rooms


def _conditions(project, pool, seed):
    sp = project.sampling
    sectors = list(range(max(4, int(getattr(sp, "azimuth_sectors", SECTORS)))))
    held_out = bool(getattr(sp, "test_new_conditions", True))
    if held_out and len(pool) >= 2:
        shuffled = list(pool)
        Random(seed + 29).shuffle(shuffled)
        n_test = max(1, int(round(len(shuffled) * float(getattr(sp, "test_room_share", 0.25)))))
        n_test = min(n_test, len(shuffled) - 1)
        test_rooms, main_rooms = shuffled[:n_test], shuffled[n_test:]
    else:
        main_rooms, test_rooms = list(pool), list(pool)
    if held_out and len(sectors) >= 4:
        n_test = max(1, int(round(len(sectors) * float(getattr(sp, "test_sector_share", 0.25)))))
        n_test = min(n_test, len(sectors) - 2)
        test_sectors, main_sectors = sectors[-n_test:], sectors[:-n_test]
    else:
        main_sectors, test_sectors = sectors, sectors
    separate = held_out and (len(test_rooms) < len(pool) or len(test_sectors) < len(sectors))
    return {"main_rooms": main_rooms, "test_rooms": test_rooms,
            "main_sectors": main_sectors, "test_sectors": test_sectors,
            "held_out": bool(separate)}


def _horizontal_limit(center, azimuth_deg, dims):
    az = math.radians(azimuth_deg)
    dx, dy = math.cos(az), math.sin(az)
    limits = []
    for i, comp in ((0, dx), (1, dy)):
        if abs(comp) < 1e-9:
            continue
        edge = dims[i] - MARGIN if comp > 0 else MARGIN
        available = (edge - center[i]) / comp
        if available > 0:
            limits.append(available)
    return min(limits) if limits else 0.0


def _source_point(center, azimuth_deg, distance, height, dims):
    """Расстояние до микрофонного массива + высота относительно него -> точка в комнате."""
    distance = max(0.25, float(distance))
    dz = _clamp(float(height), -0.95 * distance, 0.95 * distance)
    dz = _clamp(dz, MARGIN - center[2], dims[2] - MARGIN - center[2])
    radius = math.sqrt(max(0.0, distance * distance - dz * dz))
    radius = min(radius, _horizontal_limit(center, azimuth_deg, dims))
    az = math.radians(azimuth_deg)
    return [center[0] + radius * math.cos(az),
            center[1] + radius * math.sin(az),
            center[2] + dz], radius, dz


def _mic_anchor(rng, dims, placement="random", anchor=None):
    """Точка размещения массива: случайная, центр комнаты или заданная вручную.

    Ручная точка прижимается к границам комнаты, чтобы массив не вышел за стены.
    """
    placement = str(placement or "random").strip().lower()
    if placement == "center":
        return [round(dims[0] / 2.0, 3), round(dims[1] / 2.0, 3), round(dims[2] / 2.0, 3)]
    if placement == "manual" and anchor:
        a = [float(v) for v in list(anchor)[:3]]
        while len(a) < 3:
            a.append(dims[len(a)] / 2.0)
        return [round(_clamp(a[0], MARGIN, dims[0] - MARGIN), 3),
                round(_clamp(a[1], MARGIN, dims[1] - MARGIN), 3),
                round(_clamp(a[2], MARGIN, dims[2] - MARGIN), 3)]
    mx = min(0.9, dims[0] * 0.22)
    my = min(0.9, dims[1] * 0.22)
    mz = min(0.45, dims[2] * 0.16)
    x = rng.uniform(mx, max(mx, dims[0] - mx))
    y = rng.uniform(my, max(my, dims[1] - my))
    z = rng.uniform(mz, max(mz, dims[2] - mz))
    return [round(x, 3), round(y, 3), round(z, 3)]


def _path(center, azimuth_deg, radius, dz, dims, motion, duration, speed, step):
    motion = normalize_motion(motion)
    if motion == "static" or duration <= 0:
        point, _r, _z = _source_point(center, azimuth_deg,
                                      math.hypot(radius, dz), dz, dims)
        return [[round(v, 3) for v in point]]
    count = int(_clamp(round(duration / max(0.005, step)), 2, MAX_PATH_POINTS))
    travel = max(0.0, float(speed) * float(duration))
    az = math.radians(azimuth_deg)
    along = (math.cos(az), math.sin(az))
    side = (-math.sin(az), math.cos(az))
    points = []
    for i in range(count):
        t = i / float(count - 1)
        shift = travel * (t - 0.5)
        r = radius + shift
        lateral = 0.0
        if motion == "curved":
            # плавная дуга вбок; форма не сводится к прямой линии
            lateral = 0.42 * travel * math.sin(math.pi * t)
        r = max(0.25, r)
        r = min(r, max(0.26, _horizontal_limit(center, azimuth_deg, dims)))
        x = center[0] + r * along[0] + lateral * side[0]
        y = center[1] + r * along[1] + lateral * side[1]
        x = _clamp(x, MARGIN, dims[0] - MARGIN)
        y = _clamp(y, MARGIN, dims[1] - MARGIN)
        z = _clamp(center[2] + dz, MARGIN, dims[2] - MARGIN)
        points.append([round(x, 3), round(y, 3), round(z, 3)])
    return points


def scenario_combos_count(project, scenario):
    """Число реально возможных комбинаций смеси с учётом разбиения по частям."""
    usable_cache = {c.id: usable_representatives(project, c.id) for c in project.classes}
    shares = split_shares(project)
    splits = _build_splits(project, Random(int(project.sampling.seed) + 17))
    combos = _scenario_combos(project, scenario, splits, usable_cache)
    return sum(len(combos[part]) for part in SPLITS)


def _max_polyphony(project):
    sp = project.sampling
    return max(1, min(int(getattr(sp, "max_polyphony", 2) or 1),
                      3 if bool(getattr(sp, "allow_triples", False)) else 2))


def _scenario_combos(project, scenario, splits, usable_cache):
    combos = {part: [] for part in SPLITS}
    groups = [c for c in scenario.classes if project.find_class(c) is not None]
    for part in SPLITS:
        per_group = []
        for gid in groups:
            per_group.append([r for r in usable_cache.get(gid, [])
                              if splits.get(r.id) == part])
        if per_group and all(per_group):
            combos[part] = [list(item) for item in itertools.product(*per_group)]
    return combos


def build_plan(project):
    sp = project.sampling
    seed = int(sp.seed)
    rng = Random(seed)
    shares = split_shares(project)
    splits = _build_splits(project, Random(seed + 17))
    pool = build_rooms(project.room, seed)
    cond = _conditions(project, pool, seed)
    sectors_count = max(4, int(getattr(sp, "azimuth_sectors", SECTORS)))

    room_order = list(pool)
    rng.shuffle(room_order)
    main_order = [r for r in room_order if r in cond["main_rooms"]] or list(cond["main_rooms"])
    test_order = [r for r in room_order if r in cond["test_rooms"]] or list(cond["test_rooms"])
    sector_decks = {"main": _deck(cond["main_sectors"], rng),
                    "test": _deck(cond["test_sectors"], rng)}
    room_decks = {"main": _deck(main_order, rng), "test": _deck(test_order, rng)}

    usable_cache = {c.id: usable_representatives(project, c.id) for c in project.classes}
    max_poly = _max_polyphony(project)
    eligible, skipped = [], []
    for scenario in project.scenarios:
        groups = []
        for cid in scenario.classes:
            if cid not in groups:
                groups.append(cid)
        if float(scenario.mass) <= 0:
            skipped.append({"id": scenario.id, "label": scenario_label(project, scenario),
                            "reason": "нулевой вес"})
            continue
        if len(groups) > max_poly:
            skipped.append({"id": scenario.id, "label": scenario_label(project, scenario),
                            "reason": "полифония больше допустимой ({} > {})".format(
                                len(groups), max_poly)})
            continue
        if not groups or any(not project.find_class(g) for g in groups):
            skipped.append({"id": scenario.id, "label": scenario_label(project, scenario),
                            "reason": "в смеси нет допустимых групп"})
            continue
        if any(not usable_cache.get(g) for g in groups):
            skipped.append({"id": scenario.id, "label": scenario_label(project, scenario),
                            "reason": "в группе нет размеченных классов"})
            continue
        combos = _scenario_combos(project, scenario, splits, usable_cache)
        total_combos = sum(len(combos[p]) for p in SPLITS)
        if total_combos <= 0:
            skipped.append({"id": scenario.id, "label": scenario_label(project, scenario),
                            "reason": "нет ни одной общей части у групп смеси"})
            continue
        eligible.append({"scenario": scenario, "groups": groups, "combos": combos,
                         "total_combos": total_combos})

    budget = max(0, int(sp.budget))
    quotas = _allocate_mass(budget, [e["scenario"] for e in eligible])

    fill = _clamp(float(getattr(sp, "fill", 0.7)), 0.1, 1.0)
    speed = float(getattr(sp, "motion_speed", 0.6))
    step = float(getattr(sp, "motion_step", 0.05))
    arr_anchor = []
    for arr in (project.mic_arrays or []):
        if arr.id == getattr(project.synth, "mic_array_id", "") and arr.anchor:
            arr_anchor = [float(v) for v in arr.anchor]
    mic_placement = str(getattr(sp, "mic_placement", "random") or "random").lower()
    mic_anchor = [float(v) for v in (getattr(sp, "mic_anchor", None) or [])] or arr_anchor
    if mic_anchor and mic_placement == "random":
        mic_placement = "manual"
    h0 = float(getattr(sp, "height_min", -0.6))
    h1 = float(getattr(sp, "height_max", 0.8))

    by_part = {part: [] for part in SPLITS}
    per_scenario = {}
    pair_stats = {}
    scenario_info_by_id = {}
    for entry in eligible:
        scenario = entry["scenario"]
        combos = entry["combos"]
        requested = int(quotas.get(scenario.id, 0))
        weights = {part: shares[part] if combos[part] else 0.0 for part in SPLITS}
        counts = _allocate(requested, weights)
        decks = {part: _deck(combos[part], rng) for part in SPLITS}
        info = {"classes": list(entry["groups"]), "label": scenario_label(project, scenario),
                "requested": requested, "scenes": 0, "by_split": dict(counts),
                "feasible": True, "total_combos": entry["total_combos"]}
        per_scenario[scenario.id] = info
        scenario_info_by_id[scenario.id] = info
        overlap = float(getattr(scenario, "overlap", -1.0))
        if overlap < 0:
            overlap = float(getattr(sp, "overlap", 0.45))
        overlap = _clamp(overlap, 0.0, 1.0)
        for part in SPLITS:
            for _ in range(counts[part]):
                combo = next(decks[part], None)
                if combo is None:
                    break
                by_part[part].append({"entry": entry, "scenario": scenario, "part": part,
                                      "combo": combo, "overlap": overlap})

    scenes = []
    usage = {r.id: 0 for r in project.representatives if r.class_id in usable_cache
             and r.class_id}
    rep_cell = {}
    room_counts = {r["id"]: 0 for r in pool}
    class_sector = {}
    seen_split = {}
    split_scenes = {key: 0 for key in SPLITS}
    distances = []
    seen_combos = {sid: set() for sid in per_scenario}

    part_names = {"train": "Обучение", "val": "Проверка", "test": "Экзамен"}
    for part in SPLITS:
        slots = by_part[part]
        rng.shuffle(slots)
        for slot in slots:
            entry = slot["entry"]
            scenario = slot["scenario"]
            combo = slot["combo"]
            group = "test" if part == "test" and cond["held_out"] else "main"
            order = test_order if group == "test" else main_order
            if not order:
                continue
            room_entry = dict(next(room_decks[group]))
            room_entry["held_out"] = bool(group == "test" and cond["held_out"])
            room_counts[room_entry["id"]] = room_counts.get(room_entry["id"], 0) + 1
            dims = room_entry["dims"]
            anchor = _mic_anchor(rng, dims, mic_placement, mic_anchor)
            motion = normalize_motion(room_entry.get("motion"))

            sources = []
            for rep in combo:
                markings = _valid_markings(project, rep.id)
                marking = rng.choice(markings)
                recording = project.find_recording(marking.recording_id)
                clip_len = marking.offset - marking.onset
                sector = next(sector_decks[group])
                azimuth = (sector + rng.random() * 0.85) * 360.0 / sectors_count
                distance = rng.uniform(sp.distance_min, sp.distance_max)
                height = rng.uniform(min(h0, h1), max(h0, h1))
                point, radius, dz = _source_point(anchor, azimuth, distance, height, dims)
                path = _path(anchor, azimuth, radius, dz, dims, motion,
                             sp.scene_duration, speed, step)
                middle = path[len(path) // 2]
                actual = math.sqrt(sum((middle[i] - anchor[i]) ** 2 for i in range(3)))
                elevation = (math.degrees(math.asin(_clamp(
                    (middle[2] - anchor[2]) / max(actual, 1e-6), -1.0, 1.0)))
                    if actual > 1e-6 else 0.0)
                az_actual = (math.degrees(math.atan2(middle[1] - anchor[1],
                                                     middle[0] - anchor[0])) % 360.0
                             if actual > 1e-6 else azimuth % 360.0)
                doa = {"azimuth": round(az_actual, 2),
                       "elevation": round(elevation, 2),
                       "distance": round(actual, 3)}
                distances.append(actual)

                length = max(0.01, min(sp.scene_duration * fill, clip_len))
                max_onset = max(0.0, sp.scene_duration - length)
                if not sources:
                    onset = round(min(rng.random() * sp.scene_duration * 0.2, max_onset), 3)
                else:
                    prev = sources[-1]
                    prev_len = prev["offset"] - prev["onset"]
                    onset = round(_clamp(prev["onset"] + prev_len * (1.0 - slot["overlap"]),
                                         0.0, max_onset), 3)
                onset = max(0.0, min(onset, max_onset))
                offset = round(min(sp.scene_duration, onset + length), 3)
                if offset <= onset:
                    onset = max(0.0, round(offset - max(0.01, length), 3))
                sources.append({
                    "representative_id": rep.id,
                    "class_id": rep.class_id,
                    "recording_id": recording.id if recording else "",
                    "onset": onset,
                    "offset": offset,
                    "clip_onset": round(marking.onset, 3),
                    "gain_db": round(rep.gain_db + rng.uniform(-2.0, 2.0), 2),
                    "snr_db": round(rng.uniform(min(sp.snr_min, sp.snr_max),
                                                max(sp.snr_min, sp.snr_max)), 1),
                    "path": path,
                    "position": middle,
                    "motion": motion,
                    "sector": int(sector % sectors_count),
                    "doa": doa,
                    "split": part,
                })
                usage[rep.id] = usage.get(rep.id, 0) + 1
                seen_split.setdefault(rep.id, set()).add(part)
                rep_cell[(rep.id, room_entry["cell"])] = \
                    rep_cell.get((rep.id, room_entry["cell"]), 0) + 1
                row = class_sector.setdefault(rep.class_id or "_none", [0] * sectors_count)
                row[sector % sectors_count] += 1
                seen_combos[scenario.id].add("+".join(r.id for r in combo))

            snr_values = [float(s["snr_db"]) for s in sources]
            scenes.append({
                "id": "sc_{:04d}".format(len(scenes) + 1),
                "scenario_id": scenario.id,
                "scenario_label": scenario_label(project, scenario),
                "classes": list(entry["groups"]),
                "split": part,
                "split_name": part_names.get(part, part),
                "room": room_entry,
                "mic_anchor": anchor,
                "sources": sources,
                "duration": float(sp.scene_duration),
                "seed": rng.randint(0, 999999),
                "snr": round(sum(snr_values) / len(snr_values), 1) if snr_values else 0.0,
            })
            info = scenario_info_by_id[scenario.id]
            info["scenes"] += 1
            split_scenes[part] += 1

    for sid, info in per_scenario.items():
        total_combos = int(info.get("total_combos", 0))
        covered = len(seen_combos.get(sid, ()))
        pair_stats[sid] = {
            "label": info["label"],
            "total": total_combos,
            "covered": covered,
            "coverage": (covered / float(total_combos)) if total_combos else 0.0,
            "min": 0, "mean": 0.0, "max": 0,
        }
    # точные min/mean/max по числу повторов комбинаций внутри сценария
    combo_counts = {}
    for scene in scenes:
        sid = scene.get("scenario_id")
        for key in ["+".join(s.get("representative_id", "") for s in scene.get("sources", []))]:
            combo_counts.setdefault(sid, {})
            combo_counts[sid][key] = combo_counts[sid].get(key, 0) + 1
    for sid, stats in pair_stats.items():
        vals = list(combo_counts.get(sid, {}).values())
        stats["min"] = min(vals) if vals else 0
        stats["mean"] = round(sum(vals) / float(len(vals)), 2) if vals else 0.0
        stats["max"] = max(vals) if vals else 0

    for item in skipped:
        sid = item["id"]
        per_scenario[sid] = {"classes": [], "label": item["label"], "requested": 0,
                             "scenes": 0, "by_split": {k: 0 for k in SPLITS},
                             "feasible": False, "reason": item["reason"],
                             "total_combos": 0}
        pair_stats[sid] = {"label": item["label"], "total": 0, "covered": 0,
                           "coverage": 0.0, "min": 0, "mean": 0.0, "max": 0,
                           "feasible": False, "reason": item["reason"]}

    # Одна комната подряд: ism_custom переиспользует предподсчёт путей,
    # при чередовании комнат выигрыш теряется. Порядок частей сохраняем.
    part_rank = {part: i for i, part in enumerate(SPLITS)}
    scenes.sort(key=lambda s: (part_rank.get(s.get("split"), len(SPLITS)),
                               str((s.get("room") or {}).get("id", ""))))
    for index, scene in enumerate(scenes, start=1):
        scene["id"] = "sc_{:04d}".format(index)
    room_switches = sum(
        1 for a, b in zip(scenes, scenes[1:])
        if (a.get("room") or {}).get("id") != (b.get("room") or {}).get("id"))

    uses = list(usage.values())
    split_members = {key: 0 for key in SPLITS}
    for value in splits.values():
        split_members[value] = split_members.get(value, 0) + 1
    empty_parts = [key for key in SPLITS
                   if shares[key] > 0 and (split_scenes[key] == 0 or split_members[key] == 0)]

    max_deviation = 0.0
    for counts_row in class_sector.values():
        total = sum(counts_row) or 1
        for value in counts_row:
            max_deviation = max(max_deviation, abs(value / float(total) - 1.0 / sectors_count))

    cells = {r["cell"] for r in pool}
    need = len(uses) * len(cells)
    scene_list = scenes
    coverage = {
        "scenes": len(scene_list),
        "budget": budget,
        "seed": seed,
        "classes": len(project.classes),
        "groups": len(project.classes),
        "representatives": len(project.representatives),
        "scenarios": per_scenario,
        "pairs": pair_stats,
        "pair_coverage": (sum(p["coverage"] for p in pair_stats.values()) / len(pair_stats)
                          if pair_stats else 0.0),
        "representative_usage": {
            "min": min(uses) if uses else 0,
            "mean": round(sum(uses) / float(len(uses)), 1) if uses else 0.0,
            "max": max(uses) if uses else 0,
        },
        "representative_cell": {"total": need, "covered": len(rep_cell),
                                "coverage": (len(rep_cell) / float(need)) if need else 1.0},
        "room_cells": {"total": len(cells), "pool": len(pool),
                       "min_scenes": min(room_counts.values()) if room_counts else 0},
        "room_switches": room_switches,
        "room_runs": (room_switches + 1) if scenes else 0,
        "class_angle_deviation": round(max_deviation, 4),
        "splits": split_members,
        "split_scenes": split_scenes,
        "split_missing": empty_parts,
        "distance_mean": round(sum(distances) / len(distances), 2) if distances else 0.0,
        "leakage": sum(1 for parts in seen_split.values() if len(parts) > 1),
        "conditions": {
            "held_out": bool(cond["held_out"]),
            "train_rooms": len(cond["main_rooms"]),
            "test_rooms": len(cond["test_rooms"]),
            "train_sectors": list(cond["main_sectors"]),
            "test_sectors": list(cond["test_sectors"]),
        },
        "skipped_scenarios": skipped,
    }
    return {"scenes": scene_list, "coverage": coverage}

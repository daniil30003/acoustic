# -*- coding: utf-8 -*-
"""
План примеров.

Комнаты задаются одним числом; сцены раскладываются по ним непрерывными блоками,
чтобы предподсчёт движка окупался. Поглощение задаётся отдельно для стен, пола и
потолка. Источник задаётся расстоянием до сетки и высотой относительно неё.
Разбиение по звукам: обучение / проверка / экзамен, каждая часть получает звук.
"""

import itertools
import math
from random import Random

from .space import absorption_from_reflect, room_pool, t60_from_absorption

SPLITS = ("train", "val", "test")
MARGIN = 0.35
SECTORS = 12
MAX_PATH_POINTS = 64


def max_instances_for_budget(budget, class_count):
    return int(math.sqrt(2.0 * max(0, budget)) // max(1, class_count))


def max_per_class_for_scenes(scenes, class_count):
    if class_count <= 0 or scenes <= 0:
        return 0
    return int(scenes ** (1.0 / class_count))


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
    sp = project.sampling
    values = {"train": max(0.0, float(sp.split_train)),
              "val": max(0.0, float(sp.split_val)),
              "test": max(0.0, float(getattr(sp, "split_test", 0.0)))}
    total = sum(values.values())
    if total <= 0:
        return {"train": 0.7, "val": 0.15, "test": 0.15}
    return {key: value / total for key, value in values.items()}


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


def _pinned_components(project):
    """Классы, связанные одной смесью, должны жить в одной части разбиения."""
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for scenario in project.scenarios:
        pinned = [c for c in scenario.classes
                  if project.find_representative(c) is not None]
        for other in pinned[1:]:
            union(pinned[0], other)
    buckets = {}
    for rep in project.representatives:
        if rep.id in parent:
            buckets.setdefault(find(rep.id), []).append(rep.id)
    return [ids for ids in buckets.values() if len(ids) > 1]


def _build_splits(project, rng):
    shares = split_shares(project)
    splits = {}
    for leaf in project.leaf_classes():
        members = project.representatives_of(leaf.id)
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
    for rep in project.representatives:
        splits.setdefault(rep.id, "train")
    for ids in _pinned_components(project):
        votes = {}
        for rid in ids:
            part = splits.get(rid, "train")
            votes[part] = votes.get(part, 0) + 1
        chosen = max(SPLITS, key=lambda p: (votes.get(p, 0), -SPLITS.index(p)))
        for rid in ids:
            splits[rid] = chosen
    return splits


def _allocate(count, weights):
    keys = [k for k in SPLITS if weights.get(k, 0) > 0]
    result = {k: 0 for k in SPLITS}
    if not keys or count <= 0:
        return result
    total = sum(weights[k] for k in keys)
    raw = {k: count * weights[k] / total for k in keys}
    for k in keys:
        result[k] = int(raw[k])
    rest = count - sum(result.values())
    order = sorted(keys, key=lambda k: (-(raw[k] - result[k]), k))
    for i in range(rest):
        result[order[i % len(order)]] += 1
    return result


def usable_representatives(project, class_id):
    marked = project.representative_ids_with_markings()
    return [r for r in project.representatives_of(class_id) if r.id in marked]


def build_rooms(room, seed):
    """Комнаты одной ручкой. Поглощение: стены / пол / потолок отдельно.

    Порядок abs6 — [x0, x1, y0, y1, пол, потолок]: его ждут gpuRIR,
    pyroom и ism_custom.apply_perwall.
    """
    count = int(getattr(room, "rooms_count", 0) or 0)
    if count <= 0:
        return room_pool(room, seed=seed)
    rng = Random(seed + 101)
    motions = list(room.motions) or ["static"]
    w0 = float(getattr(room, "reflect_min", 0.35))
    w1 = float(getattr(room, "reflect_max", 0.75))
    f0 = float(getattr(room, "floor_reflect_min", 0.80))
    f1 = float(getattr(room, "floor_reflect_max", 0.95))
    c0 = float(getattr(room, "ceiling_reflect_min", 0.40))
    c1 = float(getattr(room, "ceiling_reflect_max", 0.70))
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
        mean = sum(abs6) / 6.0
        motion = motions[i % len(motions)]
        rooms.append({
            "id": "r{:03d}".format(i),
            "cell": "cell_{}_{}_{}".format(int(dims[0] // 2), int(dims[1] // 2), motion),
            "motion": motion,
            "dims": dims,
            "reflect": round(walls, 3),
            "t60": round(t60_from_absorption(dims, mean), 3),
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
    """Расстояние до сетки + высота относительно неё -> точка внутри комнаты."""
    distance = max(0.25, float(distance))
    dz = _clamp(float(height), -0.95 * distance, 0.95 * distance)
    dz = _clamp(dz, MARGIN - center[2], dims[2] - MARGIN - center[2])
    radius = math.sqrt(max(0.0, distance * distance - dz * dz))
    radius = min(radius, _horizontal_limit(center, azimuth_deg, dims))
    az = math.radians(azimuth_deg)
    return [center[0] + radius * math.cos(az),
            center[1] + radius * math.sin(az),
            center[2] + dz], radius, dz


def _path(center, azimuth_deg, radius, dz, dims, motion, duration, speed, step):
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
        if motion == "walk":
            lateral = 0.25 * travel * math.sin(2.0 * math.pi * t)
        r = max(0.25, r)
        r = min(r, _horizontal_limit(center, azimuth_deg, dims))
        x = center[0] + r * along[0] + lateral * side[0]
        y = center[1] + r * along[1] + lateral * side[1]
        x = _clamp(x, MARGIN, dims[0] - MARGIN)
        y = _clamp(y, MARGIN, dims[1] - MARGIN)
        z = _clamp(center[2] + dz, MARGIN, dims[2] - MARGIN)
        points.append([round(x, 3), round(y, 3), round(z, 3)])
    return points


def build_plan(project):
    sp = project.sampling
    room = project.room
    seed = int(sp.seed)
    rng = Random(seed)

    splits = _build_splits(project, Random(seed + 17))
    shares = split_shares(project)
    pool = build_rooms(room, seed)
    cond = _conditions(project, pool, seed)
    sectors_count = max(4, int(getattr(sp, "azimuth_sectors", SECTORS)))

    room_order = list(pool)
    rng.shuffle(room_order)
    main_order = [r for r in room_order if r in cond["main_rooms"]] or list(cond["main_rooms"])
    test_order = [r for r in room_order if r in cond["test_rooms"]] or list(cond["test_rooms"])
    sector_decks = {"main": _deck(cond["main_sectors"], rng),
                    "test": _deck(cond["test_sectors"], rng)}

    scenarios = [s for s in project.scenarios
                 if s.mass > 0 and all(usable_representatives(project, c) for c in s.classes)]
    total_mass = sum(s.mass for s in scenarios) or 1.0
    expected = sum(int(round(sp.budget * s.mass / total_mass)) for s in scenarios) or 1
    fill = _clamp(float(getattr(sp, "fill", 0.7)), 0.1, 1.0)
    speed = float(getattr(sp, "motion_speed", 0.6))
    step = float(getattr(sp, "motion_step", 0.05))
    h0 = float(getattr(sp, "height_min", -0.6))
    h1 = float(getattr(sp, "height_max", 0.8))

    scenes = []
    per_scenario = {}
    pair_stats = {}
    usage = {rep.id: 0 for rep in project.representatives}
    rep_cell = {}
    room_counts = {}
    class_sector = {}
    seen_split = {}
    split_scenes = {key: 0 for key in SPLITS}
    distances = []

    for scenario in scenarios:
        requested = int(round(sp.budget * scenario.mass / total_mass))
        combos = {}
        for part in SPLITS:
            per_class = [[r for r in usable_representatives(project, c)
                          if splits.get(r.id) == part] for c in scenario.classes]
            combos[part] = ([] if any(not g for g in per_class)
                            else [list(item) for item in itertools.product(*per_class)])
        weights = {part: shares[part] if combos[part] else 0.0 for part in SPLITS}
        counts = _allocate(requested, weights)
        info = {"classes": list(scenario.classes), "requested": requested,
                "scenes": 0, "by_split": {}}
        decks = {part: _deck(combos[part], rng) for part in SPLITS}
        repeats = {}
        total_combos = sum(len(combos[part]) for part in SPLITS)
        overlap = float(getattr(scenario, "overlap", -1.0))
        if overlap < 0:
            overlap = float(getattr(sp, "overlap", 0.45))
        overlap = _clamp(overlap, 0.0, 1.0)

        for part in SPLITS:
            info["by_split"][part] = counts[part]
            group = "test" if part == "test" and cond["held_out"] else "main"
            order = test_order if group == "test" else main_order
            for _ in range(counts[part]):
                combo = next(decks[part], None)
                if combo is None:
                    break
                key = "+".join(rep.id for rep in combo)
                repeats[key] = repeats.get(key, 0) + 1

                index = min(len(order) - 1, len(scenes) * len(order) // max(1, expected))
                room_entry = dict(order[max(0, index)])
                room_entry["held_out"] = (group == "test")
                room_counts[room_entry["id"]] = room_counts.get(room_entry["id"], 0) + 1
                dims = room_entry["dims"]
                center = [dims[0] / 2.0, dims[1] / 2.0, dims[2] / 2.0]

                sources = []
                for s_index, rep in enumerate(combo):
                    markings = project.markings_of_representative(rep.id)
                    marking = rng.choice(markings)
                    recording = project.find_recording(marking.recording_id)
                    clip_len = marking.offset - marking.onset

                    sector = next(sector_decks[group])
                    azimuth = (sector + rng.random() * 0.85) * 360.0 / sectors_count
                    distance = rng.uniform(sp.distance_min, sp.distance_max)
                    height = rng.uniform(min(h0, h1), max(h0, h1))
                    point, radius, dz = _source_point(center, azimuth, distance, height, dims)
                    path = _path(center, azimuth, radius, dz, dims,
                                 room_entry["motion"], sp.scene_duration, speed, step)
                    middle = path[len(path) // 2]
                    actual = math.sqrt(sum((middle[i] - center[i]) ** 2 for i in range(3)))
                    elevation = (math.degrees(math.asin(_clamp(dz / max(actual, 1e-6), -1.0, 1.0)))
                                 if actual > 1e-6 else 0.0)
                    doa = {"azimuth": round(azimuth % 360.0, 2),
                           "elevation": round(elevation, 2),
                           "distance": round(actual, 3)}
                    distances.append(actual)

                    length = min(sp.scene_duration * fill, clip_len)
                    if s_index == 0:
                        onset = round(rng.random() * sp.scene_duration * 0.2, 3)
                    else:
                        base = sources[0]["onset"]
                        prev = sources[0]["offset"] - base
                        onset = round(_clamp(base + prev * (1.0 - overlap), 0.0,
                                             max(0.0, sp.scene_duration - length)), 3)
                    sources.append({
                        "representative_id": rep.id,
                        "class_id": rep.class_id,
                        "recording_id": recording.id if recording else "",
                        "onset": onset,
                        "offset": round(onset + length, 3),
                        "clip_onset": round(marking.onset, 3),
                        "gain_db": round(rep.gain_db + rng.uniform(-2.0, 2.0), 2),
                        "path": path,
                        "position": middle,
                        "motion": room_entry["motion"],
                        "doa": doa,
                        "split": part,
                    })
                    usage[rep.id] = usage.get(rep.id, 0) + 1
                    seen_split.setdefault(rep.id, set()).add(part)
                    rep_cell[(rep.id, room_entry["cell"])] = \
                        rep_cell.get((rep.id, room_entry["cell"]), 0) + 1
                    row = class_sector.setdefault(rep.class_id or "_none", [0] * sectors_count)
                    row[sector % sectors_count] += 1

                scenes.append({
                    "id": "sc_{:04d}".format(len(scenes) + 1),
                    "scenario_id": scenario.id,
                    "classes": list(scenario.classes),
                    "split": part,
                    "room": room_entry,
                    "sources": sources,
                    "duration": float(sp.scene_duration),
                    "seed": rng.randint(0, 999999),
                    "snr": round(rng.uniform(sp.snr_min, sp.snr_max), 1),
                })
                info["scenes"] += 1
                split_scenes[part] += 1

        values = list(repeats.values())
        pair_stats[scenario.id] = {
            "total": total_combos,
            "covered": len(repeats),
            "coverage": (len(repeats) / float(total_combos)) if total_combos else 1.0,
            "min": min(values) if values else 0,
            "mean": round(sum(values) / float(len(values)), 2) if values else 0.0,
            "max": max(values) if values else 0,
        }
        per_scenario[scenario.id] = info

    need = len(project.representatives) * len({r["cell"] for r in pool})
    uses = [usage[r.id] for r in project.representatives]
    split_members = {key: 0 for key in SPLITS}
    for value in splits.values():
        split_members[value] = split_members.get(value, 0) + 1
    empty_parts = [key for key in SPLITS if shares[key] > 0 and split_members[key] == 0]

    max_deviation = 0.0
    for counts_row in class_sector.values():
        total = sum(counts_row) or 1
        for value in counts_row:
            max_deviation = max(max_deviation, abs(value / float(total) - 1.0 / sectors_count))

    coverage = {
        "scenes": len(scenes),
        "budget": int(sp.budget),
        "seed": seed,
        "classes": len(project.leaf_classes()),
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
        "room_cells": {"total": len({r["cell"] for r in pool}), "pool": len(pool),
                       "min_scenes": min(room_counts.values()) if room_counts else 0},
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
    }
    return {"scenes": scenes, "coverage": coverage}

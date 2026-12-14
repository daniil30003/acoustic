# -*- coding: utf-8 -*-
"""
План примеров.

Деление по звукам: обучение / проверка / экзамен — непересекающиеся наборы
представителей, каждая включённая часть получает хотя бы один звук.
Экзамен дополнительно получает свои комнаты и свои стороны вокруг микрофона.
Комбинации собираются по всем классам сценария: один, два или три звука.
"""

import itertools
import math
from random import Random

from .space import room_cells, room_pool

SPLITS = ("train", "val", "test")
MARGIN = 0.35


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
    """Раскладывает n звуков по частям; включённая часть не остаётся пустой."""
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


def _conditions(project, pool, seed):
    sp = project.sampling
    sectors = list(range(max(4, int(sp.azimuth_sectors))))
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


def _direction(azimuth_deg, elevation_deg):
    az, el = math.radians(azimuth_deg), math.radians(elevation_deg)
    return (math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el))


def _room_limit(center, direction, dims):
    """Сколько метров можно пройти по лучу, не выходя из комнаты."""
    limits = []
    for i in range(3):
        component = direction[i]
        if abs(component) < 1e-9:
            continue
        edge = dims[i] - MARGIN if component > 0 else MARGIN
        available = (edge - center[i]) / component
        if available > 0:
            limits.append(available)
    return min(limits) if limits else 0.0


def _path(center, direction, distance, limit, motion, duration):
    """Движение вдоль луча: сторона и высота не меняются, звук остаётся в комнате."""
    headroom = max(0.0, limit - distance)
    if motion == "static":
        amplitude = 0.0
    elif motion == "linear":
        amplitude = min(1.2, 0.25 * duration, headroom + distance * 0.35)
    else:
        amplitude = min(0.8, 0.15 * duration, headroom + distance * 0.25)

    def at(t):
        offset = amplitude * (t - 0.5)
        current = _clamp(distance + offset, 0.25, max(0.25, limit))
        return [round(center[i] + direction[i] * current, 3) for i in range(3)]

    return [at(0.5)] if motion == "static" else [at(0.0), at(0.5), at(1.0)]


def build_plan(project):
    sp = project.sampling
    room = project.room
    seed = int(sp.seed)
    rng = Random(seed)

    splits = _build_splits(project, Random(seed + 17))
    shares = split_shares(project)
    pool = room_pool(room, seed=seed)
    cond = _conditions(project, pool, seed)
    cells = room_cells(room)

    room_decks = {"main": _deck(cond["main_rooms"], rng),
                  "test": _deck(cond["test_rooms"], rng)}
    sector_decks = {"main": _deck(cond["main_sectors"], rng),
                    "test": _deck(cond["test_sectors"], rng)}
    cell_deck = _deck(cells, rng)

    scenarios = [s for s in project.scenarios
                 if s.mass > 0 and all(usable_representatives(project, c) for c in s.classes)]
    total_mass = sum(s.mass for s in scenarios) or 1.0
    sectors_count = max(4, int(sp.azimuth_sectors))

    scenes = []
    per_scenario = {}
    pair_stats = {}
    usage = {rep.id: 0 for rep in project.representatives}
    rep_cell = {}
    cell_counts = {}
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
            if any(not group for group in per_class):
                combos[part] = []
            else:
                combos[part] = [list(item) for item in itertools.product(*per_class)]

        weights = {part: shares[part] if combos[part] else 0.0 for part in SPLITS}
        counts = _allocate(requested, weights)
        info = {"classes": list(scenario.classes), "requested": requested,
                "scenes": 0, "by_split": {}}
        decks = {part: _deck(combos[part], rng) for part in SPLITS}
        repeats = {}
        total_combos = sum(len(combos[part]) for part in SPLITS)

        for part in SPLITS:
            info["by_split"][part] = counts[part]
            group = "test" if part == "test" and cond["held_out"] else "main"
            for _ in range(counts[part]):
                combo = next(decks[part], None)
                if combo is None:
                    break
                key = "+".join(rep.id for rep in combo)
                repeats[key] = repeats.get(key, 0) + 1

                cell = next(cell_deck)
                room_entry = dict(next(room_decks[group]))
                room_entry["held_out"] = (group == "test")
                cell_counts[cell["id"]] = cell_counts.get(cell["id"], 0) + 1
                dims = room_entry["dims"]
                center = [dims[0] / 2.0, dims[1] / 2.0, dims[2] / 2.0]

                sources = []
                poly = min(len(combo), max(1, int(sp.max_polyphony)))
                for s_index in range(poly):
                    rep = combo[s_index]
                    markings = project.markings_of_representative(rep.id)
                    marking = rng.choice(markings)
                    recording = project.find_recording(marking.recording_id)
                    clip_len = marking.offset - marking.onset

                    sector = next(sector_decks[group])
                    azimuth = (sector + rng.random() * 0.85) * 360.0 / sectors_count
                    elevation = rng.uniform(sp.elevation_min, sp.elevation_max)
                    direction = _direction(azimuth, elevation)
                    limit = _room_limit(center, direction, dims)
                    distance = max(0.25, min(rng.uniform(sp.distance_min, sp.distance_max),
                                             limit))
                    path = _path(center, direction, distance, limit,
                                 room_entry["motion"], sp.scene_duration)
                    middle = path[len(path) // 2]
                    doa = {"azimuth": round(azimuth % 360.0, 2),
                           "elevation": round(elevation, 2),
                           "distance": round(distance, 3)}
                    distances.append(distance)

                    length = min(sp.scene_duration * 0.7, clip_len)
                    if s_index == 0:
                        onset = round(rng.random() * sp.scene_duration * 0.2, 3)
                    else:
                        base = sources[0]["onset"]
                        shift = -length * 0.4 if rng.random() < sp.overlap else length * 0.9
                        onset = round(_clamp(base + shift, 0.0,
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

    need = len(project.representatives) * len(cells)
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
        "room_cells": {"total": len(cells), "pool": len(pool),
                       "min_scenes": min(cell_counts.values()) if cell_counts else 0},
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

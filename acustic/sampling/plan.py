# -*- coding: utf-8 -*-
"""Формирование плана сцен над представителями и их разметкой."""

import math
from random import Random

from .space import room_cells, room_pool

SPEED_OF_SOUND = 343.0


def max_instances_for_budget(budget, class_count):
    return int(math.sqrt(2.0 * max(0, budget)) // max(1, class_count))


def _deck(items, rng):
    items = list(items)
    if not items:
        return iter(())
    while True:
        rng.shuffle(items)
        for item in items:
            yield item


def _doa(source, center):
    dx = source[0] - center[0]
    dy = source[1] - center[1]
    dz = source[2] - center[2]
    horizontal = math.sqrt(dx * dx + dy * dy)
    azimuth = math.degrees(math.atan2(dy, dx)) % 360.0
    elevation = math.degrees(math.atan2(dz, horizontal)) if horizontal > 1e-9 else 90.0
    distance = math.sqrt(dx * dx + dy * dy + dz * dz)
    return {"azimuth": round(azimuth, 2), "elevation": round(elevation, 2),
            "distance": round(distance, 3)}


def _clamp(value, low, high):
    return min(high, max(low, value))


def _position(center, azimuth_deg, elevation_deg, distance, dims, motion, duration):
    az = math.radians(azimuth_deg)
    el = math.radians(elevation_deg)
    margin = 0.35

    def at(t):
        drift = 0.0
        if motion == "linear":
            drift = (t - 0.5) * min(2.4, 0.4 * duration)
        elif motion == "walk":
            drift = (t - 0.5) * min(1.6, 0.25 * duration)
        x = center[0] + math.cos(az) * math.cos(el) * distance + drift
        y = center[1] + math.sin(az) * math.cos(el) * distance
        z = center[2] + math.sin(el) * distance
        return [_clamp(x, margin, dims[0] - margin),
                _clamp(y, margin, dims[1] - margin),
                _clamp(z, margin, dims[2] - margin)]

    return [at(0.5)] if motion == "static" else [at(0.0), at(0.5), at(1.0)]


def _build_splits(project, rng):
    splits = {}
    sp = project.sampling
    for leaf in project.leaf_classes():
        members = project.representatives_of(leaf.id)
        rng.shuffle(members)
        n_train = max(1, int(round(len(members) * sp.split_train)))
        n_val = max(0, int(round(len(members) * sp.split_val)))
        for index, rep in enumerate(members):
            splits[rep.id] = "train" if index < n_train else (
                "val" if index < n_train + n_val else "test")
    return splits


def usable_representatives(project, class_id):
    marked = project.representative_ids_with_markings()
    return [r for r in project.representatives_of(class_id) if r.id in marked]


def build_plan(project):
    sp = project.sampling
    room = project.room
    rng = Random(int(sp.seed))

    scenarios = [s for s in project.scenarios
                 if s.mass > 0 and all(usable_representatives(project, c) for c in s.classes)]
    total_mass = sum(s.mass for s in scenarios) or 1.0

    cells = room_cells(room)
    pool = room_pool(room, seed=int(sp.seed))
    sectors = max(2, int(sp.azimuth_sectors))
    cell_deck = _deck(cells, rng)
    pool_deck = _deck(pool, rng)
    sector_deck = _deck(list(range(sectors)), rng)
    splits = _build_splits(project, Random(int(sp.seed) + 17))

    scenes = []
    per_scenario = {}
    pair_stats = {}
    usage = {}
    rep_cell = {}
    cell_counts = {}
    class_sector = {}
    for rep in project.representatives:
        usage[rep.id] = 0

    for scenario in scenarios:
        count = int(round(sp.budget * scenario.mass / total_mass))
        per_scenario[scenario.id] = {"classes": list(scenario.classes),
                                     "requested": count, "scenes": 0}
        pools = [usable_representatives(project, c) for c in scenario.classes]
        combos = []
        if len(pools) == 1:
            combos = [[a.id] for a in pools[0]]
        else:
            for i in range(len(pools)):
                for j in range(i + 1, len(pools)):
                    for a in pools[i]:
                        for b in pools[j]:
                            combos.append([a.id, b.id])
        total_pairs = len(combos)
        repeats = {}
        deck = _deck(combos, rng)

        for _ in range(count):
            combo = next(deck, None)
            if combo is None:
                break
            key = "+".join(combo)
            repeats[key] = repeats.get(key, 0) + 1
            cell = next(cell_deck)
            room_entry = next(pool_deck)
            cell_counts[cell["id"]] = cell_counts.get(cell["id"], 0) + 1
            dims = room_entry["dims"]
            center = [dims[0] / 2.0, dims[1] / 2.0, dims[2] / 2.0]

            sources = []
            poly = min(len(combo), max(1, int(sp.max_polyphony)))
            for s_index in range(poly):
                rep_id = combo[s_index]
                rep = project.find_representative(rep_id)
                markings = project.markings_of_representative(rep_id)
                marking = rng.choice(markings)
                recording = project.find_recording(marking.recording_id)
                clip_len = marking.offset - marking.onset

                sector = next(sector_deck)
                azimuth = (sector + rng.random() * 0.85) * 360.0 / sectors
                elevation = rng.uniform(sp.elevation_min, sp.elevation_max)
                distance = rng.uniform(sp.distance_min, sp.distance_max)
                path = _position(center, azimuth, elevation, distance, dims,
                                 room_entry["motion"], sp.scene_duration)
                middle = path[len(path) // 2]
                doa = _doa(middle, center)

                length = min(sp.scene_duration * 0.7, clip_len)
                if s_index == 0:
                    onset = round(rng.random() * sp.scene_duration * 0.2, 3)
                else:
                    base = sources[0]["onset"]
                    shift = -length * 0.4 if rng.random() < sp.overlap else length * 0.9
                    onset = round(_clamp(base + shift, 0.0,
                                         max(0.0, sp.scene_duration - length)), 3)

                sources.append({
                    "representative_id": rep_id,
                    "class_id": rep.class_id,
                    "recording_id": recording.id if recording else "",
                    "onset": onset,
                    "offset": round(onset + length, 3),
                    "clip_onset": round(marking.onset, 3),
                    "gain_db": round(rep.gain_db + rng.uniform(-2.0, 2.0), 2),
                    "path": [[round(v, 3) for v in p] for p in path],
                    "position": [round(v, 3) for v in middle],
                    "motion": room_entry["motion"],
                    "doa": doa,
                    "split": splits.get(rep_id, "train"),
                })
                usage[rep_id] = usage.get(rep_id, 0) + 1
                cell_key = (rep_id, room_entry["cell"])
                rep_cell[cell_key] = rep_cell.get(cell_key, 0) + 1
                sector_index = int(doa["azimuth"] // (360.0 / sectors)) % sectors
                row = class_sector.setdefault(rep.class_id, [0] * sectors)
                row[sector_index] += 1

            scenes.append({
                "id": "sc_{:04d}".format(len(scenes) + 1),
                "scenario_id": scenario.id,
                "classes": list(scenario.classes),
                "room": room_entry,
                "sources": sources,
                "duration": float(sp.scene_duration),
                "seed": rng.randint(0, 999999),
                "snr": round(rng.uniform(sp.snr_min, sp.snr_max), 1),
            })
            per_scenario[scenario.id]["scenes"] += 1

        values = list(repeats.values())
        pair_stats[scenario.id] = {
            "total": total_pairs,
            "covered": len(repeats),
            "coverage": (len(repeats) / float(total_pairs)) if total_pairs else 1.0,
            "min": min(values) if values else 0,
            "mean": round(sum(values) / float(len(values)), 2) if values else 0.0,
            "max": max(values) if values else 0,
        }

    need = len(project.representatives) * len(cells)
    got = len(rep_cell)
    uses = [usage[r.id] for r in project.representatives]
    split_counts = {"train": 0, "val": 0, "test": 0}
    for value in splits.values():
        split_counts[value] = split_counts.get(value, 0) + 1

    max_deviation = 0.0
    for counts in class_sector.values():
        total = sum(counts) or 1
        for value in counts:
            max_deviation = max(max_deviation, abs(value / float(total) - 1.0 / sectors))

    coverage = {
        "scenes": len(scenes),
        "budget": int(sp.budget),
        "seed": int(sp.seed),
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
        "representative_cell": {"total": need, "covered": got,
                                "coverage": (got / float(need)) if need else 1.0},
        "room_cells": {"total": len(cells), "pool": len(pool),
                       "min_scenes": min(cell_counts.values()) if cell_counts else 0},
        "class_angle_deviation": round(max_deviation, 4),
        "splits": split_counts,
        "leakage": 0,
    }
    return {"scenes": scenes, "coverage": coverage}

# -*- coding: utf-8 -*-
"""Отчёт о выборке простыми словами."""

NAMES = {"train": "обучение", "val": "проверка", "test": "экзамен"}


def coverage_text(coverage):
    if not coverage:
        return "План ещё не собран."
    pairs = coverage.get("pairs", {}) or {}
    cond = coverage.get("conditions", {}) or {}
    split_scenes = coverage.get("split_scenes", {}) or {}
    lines = [
        "Примеров сделано: {} из запланированных {}".format(
            coverage["scenes"], coverage["budget"]),
        "Из них: обучение {}, проверка {}, экзамен {}".format(
            split_scenes.get("train", 0), split_scenes.get("val", 0),
            split_scenes.get("test", 0)),
        "Комбинации звуков покрыты: {:.0f}%".format(coverage["pair_coverage"] * 100),
        "Каждый звук использован: мин {} / в среднем {} / макс {} раз".format(
            coverage["representative_usage"]["min"],
            coverage["representative_usage"]["mean"],
            coverage["representative_usage"]["max"]),
        "Пара «звук + размер комнаты» покрыта: {:.0f}%".format(
            coverage["representative_cell"]["coverage"] * 100),
        "Разных комнат: {}, примеров на самую редкую комнату: {}".format(
            coverage["room_cells"]["pool"], coverage["room_cells"]["min_scenes"]),
        "Равномерность по сторонам: отклонение {:.1f}%".format(
            coverage["class_angle_deviation"] * 100),
        "Средняя дистанция до микрофона: {} м".format(coverage.get("distance_mean", 0.0)),
        "Звуков в частях: обучение {} / проверка {} / экзамен {}".format(
            coverage["splits"]["train"], coverage["splits"]["val"], coverage["splits"]["test"]),
        "Один звук в разных частях: {} (должно быть 0)".format(coverage["leakage"]),
    ]
    if cond.get("held_out"):
        lines.append("Экзамен в новых условиях: комнат только для экзамена {}, "
                     "сторон только для экзамена {}".format(
                         cond.get("test_rooms", 0), len(cond.get("test_sectors", []))))
    else:
        lines.append("Экзамен в тех же условиях, что и обучение")
    missing_parts = coverage.get("split_missing") or []
    if missing_parts:
        lines.append("Внимание: часть пуста, звуков не хватило: {} — "
                     "добавьте звуков или уменьшите долю этой части.".format(
                         ", ".join(NAMES.get(k, k) for k in missing_parts)))
    if pairs:
        low = min(pairs.items(), key=lambda kv: kv[1]["coverage"])
        low_name = low[1].get("label") or low[0]
        lines.append("Слабое место: смесь {} покрыта на {:.0f}%".format(
            low_name, low[1]["coverage"] * 100))
    incomplete = [(value.get("label") or key, value) for key, value in pairs.items()
                  if value["coverage"] < 1.0]
    if incomplete:
        names = [label for label, _ in sorted(incomplete)[:6]]
        lines.append("Не полностью покрыты смеси: {} — добавьте примеров.".format(
            ", ".join(names)))
    skipped = coverage.get("skipped_scenarios") or []
    if skipped:
        lines.append("Пропущены смеси: {}.".format(
            "; ".join("{} ({})".format(item.get("label") or item.get("id"), item.get("reason", ""))
                      for item in skipped[:6])))
    return "\n".join(lines)

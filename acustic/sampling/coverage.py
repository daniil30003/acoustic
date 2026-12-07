# -*- coding: utf-8 -*-
"""Человекочитаемый отчёт о покрытии плана."""


def coverage_text(coverage):
    if not coverage:
        return "План не собран."
    return "\n".join([
        "Сцен: {} из бюджета {}".format(coverage["scenes"], coverage["budget"]),
        "Классов: {}   Представителей: {}".format(
            coverage["classes"], coverage["representatives"]),
        "Покрытие пар: {:.1f}%".format(coverage["pair_coverage"] * 100),
        "Использование представителей: мин {} / средн {} / макс {}".format(
            coverage["representative_usage"]["min"],
            coverage["representative_usage"]["mean"],
            coverage["representative_usage"]["max"]),
        "Представитель x ячейка комнаты: {} из {} ({:.1f}%)".format(
            coverage["representative_cell"]["covered"],
            coverage["representative_cell"]["total"],
            coverage["representative_cell"]["coverage"] * 100),
        "Ячеек комнат: {}   Пул комнат: {}   Минимум сцен на ячейку: {}".format(
            coverage["room_cells"]["total"],
            coverage["room_cells"]["pool"],
            coverage["room_cells"]["min_scenes"]),
        "Отклонение класс x сектор: {:.2f}%".format(coverage["class_angle_deviation"] * 100),
        "Сплит train/val/test: {} / {} / {}".format(
            coverage["splits"]["train"], coverage["splits"]["val"], coverage["splits"]["test"]),
        "Утечек представителей между сплитами: {}".format(coverage["leakage"]),
    ])

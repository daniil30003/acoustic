# -*- coding: utf-8 -*-
"""Читаемые идентификаторы: транслитерация вместо выбрасывания кириллицы."""

import re

TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "h", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu",
    "я": "ya", "і": "i", "ї": "yi", "є": "ye", "ґ": "g",
}


def transliterate(text):
    return "".join(TRANSLIT.get(ch, ch) for ch in str(text).lower())


def slugify(text, existing=(), fallback="id"):
    base = re.sub(r"[^a-z0-9_\-]+", "_", transliterate(text))
    base = re.sub(r"_{2,}", "_", base).strip("_-")
    if not base:
        base = fallback
    taken = set(existing)
    candidate, index = base, 2
    while candidate in taken:
        candidate = "{}_{}".format(base, index)
        index += 1
    return candidate

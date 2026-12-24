# -*- coding: utf-8 -*-
import os
import tempfile

# Тесты не должны писать кэш ISM в домашний каталог пользователя.
os.environ.setdefault(
    "ISM_CACHE_DIR",
    os.path.join(tempfile.gettempdir(), "acustic_test_ism_cache"),
)

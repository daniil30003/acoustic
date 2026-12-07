# Развёртывание

## Вариант 1: из исходников (рекомендуется)

Подходит для Astra Linux и Windows 10, не требует сборки.

    git clone <репозиторий> acustic
    cd acustic
    python3 -m venv .venv
    source .venv/bin/activate        # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    python check_env.py
    python run.py

Системные пакеты, которые должны стоять на Astra (обычно уже есть в desktop-образе):

    python3, python3-pip, libgl1, libxcb-* , libxkbcommon0,
    библиотеки Qt Multimedia (ffmpeg поставляется вместе с колёсами PySide6)

Если репозиторий PySide6 недоступен на целевой машине, поставьте PySide2:

    pip install PySide2 numpy pyqtgraph

Модуль acustic/qt.py переключится автоматически.

## Вариант 2: офлайн-установка

На машине с интернетом:

    pip download -r requirements.txt -d wheelhouse
    pip download pyinstaller -d wheelhouse

Перенесите папку wheelhouse и репозиторий. На целевой машине:

    python3 -m venv .venv
    source .venv/bin/activate
    pip install --no-index --find-links wheelhouse -r requirements.txt
    python run.py

## Вариант 3: переносимая папка (PyInstaller)

    packaging/build_windows.bat      # Windows
    packaging/build_linux.sh         # Linux / Astra

Результат: dist/acustic/ — папка с исполняемым файлом и библиотеками.
Копируется на целевую машину целиком, Python не нужен.
Для Linux перенос возможен только на машину с теми же системными библиотеками
(GL, xcb); для разных дистрибутивов используйте вариант 1 или 2.

## GPU-плагин (опционально)

Процессорные движки работают всегда. CUDA-бэкенды подключаются отдельно:

    pip install --no-index --find-links wheelhouse cupy-cuda12x gpurir
    python -m reverb_bridge --port 8765

После этого в реестре движков gpurir и ism_cupy станут доступны.
Ядро приложения при этом не меняется.

## Проверка после установки

    python check_env.py          # Python, Qt, numpy, pyqtgraph, звук
    python -m unittest discover -s tests -v
    python run.py                # окно, создание проекта, рендер двух сцен

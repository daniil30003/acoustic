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

В `requirements.txt` входят PySide6, numpy, pyqtgraph и pyroomacoustics (CPU).
Для Linux-сборки pyroomacoustics может потребовать компилятор/колёса scipy.

Системные пакеты для Astra (обычно уже есть в desktop-образе):

    python3, python3-pip, libgl1, libxcb-* , libxkbcommon0,
    библиотеки Qt Multimedia (ffmpeg поставляется вместе с колёсами PySide6)

PySide2 в коде поддержан как запасной вариант, но для Python 3.11/3.12
готовых колёс может не быть — используйте Python версии, для которой PySide2
доступен, либо ставьте PySide6.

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

Результат: `dist/acustic/` — папка с исполняемым файлом и библиотеками.
Копируется на целевую машину целиком, Python не нужен. В сборку включены
`simulators/` (адаптеры движков) и `demo_assets/` (встроенный пример).
Для Linux перенос возможен только на машину с теми же системными библиотеками
(GL, xcb); для разных дистрибутивов используйте вариант 1 или 2.

## Движки

- `ism_custom` — встроенный CPU-движок, работает всегда.
- `pyroom` — pyroomacoustics (CPU), ставится из `requirements.txt`.
- `gpurir` — опционально: нужен пакет gpuRIR и CUDA.
- `ism_custom_gpu` — опционально: нужен cupy-cuda12x и CUDA.

Недоступные движки видны в списке с причиной (нет зависимости/CUDA).
Проверить движки без окна: `python tools/engines_report.py`.
GPU-пакеты (cupy, gpuRIR) в репозиторий не входят и устанавливаются отдельно.

## Проверка после установки

    python check_env.py          # Python, Qt, numpy, pyqtgraph, звук
    python -m unittest discover -s tests -v
    python run.py                # выбор проекта/демо-пример, затем работа в окне

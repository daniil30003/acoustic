# acustic

Оконное приложение для подготовки пространственного аудиодатасета:
классы, представители, ручная разметка, управление выборкой, синтез
импульсных откликов и экспорт. Работает на Astra Linux и Windows 10.

## Быстрый старт

    python -m venv .venv
    .venv\Scripts\activate          # Windows
    source .venv/bin/activate       # Linux
    pip install -r requirements.txt
    python check_env.py
    python run.py

Подробности установки и офлайн-развёртывания: docs/DEPLOY.md.

## Этапы работы

1. **Классы** — иерархия с алиасами.
2. **Представители** — WAV-файлы с классом, весом и усилением.
3. **Разметка** — волна, регионы, числовые интервалы, авто-интервалы, отмена.
4. **Выборка** — комнаты, сценарии с массами, план сцен, отчёт покрытия.
5. **Синтез** — движки (встроенный ISM, ism_custom, pyroomacoustics),
   фоновый рендер, многоканальные WAV, events.csv, manifest.json.
6. **Экспорт** — ZIP датасета, отдельные CSV, отчёт покрытия, проект.

## Форматы обмена

    instances.csv    instance_id,file,class_id,weight,gain_db,duration_s,sample_rate,license,note
    annotations.csv  instance_id,onset,offset,label,confidence,source,note
    taxonomy.csv     class_id,name,parent_id,aliases
    scenes.csv       scene_id,...,azimuth,elevation,distance,split

Время в секундах. DOA в градусах относительно центра микрофонного массива
(тетраэдр, 4 канала).

## Хранение

Проект — папка с project.json, assets/, exports/, backups/.
JSON читается глазами; при необходимости мигрируем на SQLite,
слой acustic/model/json_store.py изолирован.

## Синтез

По умолчанию встроенный CPU-движок: метод зеркальных источников и
статистический поздний хвост, только numpy. Существующий движок ism_custom
подключается автоматически, если в корне репозитория есть пакеты core, scene,
precomputation. GPU-движки — опциональный плагин, см. docs/DEPLOY.md.

## Проверка

    python -m unittest discover -s tests -v

## Структура

    acustic/          приложение (qt, model, io, audio, sampling, synth, ui, worker)
    core/ scene/ precomputation/ ism_custom/ simulators/ tracing/ utils/
                      существующий код синтеза, импортируется без изменений
    packaging/        spec-файл и скрипты сборки PyInstaller
    docs/             STRUCTURE.md, DEPLOY.md
    tests/            юнит-тесты

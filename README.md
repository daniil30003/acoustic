# acustic

Оконное приложение для подготовки пространственного аудиодатасета:
группы и классы, ручная разметка, выборка по группам, синтез импульсных
откликов и экспорт. Работает на Astra Linux и Windows 10.

## Быстрый старт

    python -m venv .venv
    .venv\Scripts\activate          # Windows
    source .venv/bin/activate       # Linux
    pip install -r requirements.txt
    python check_env.py
    python run.py

При запуске без открытого проекта приложение просит выбрать проект и не даёт
работать вне проекта. Пункт **Проект → Демо-пример (Образцы)** создаёт готовый
проект из встроенных примеров: группы, классы, разметка, смеси и план — можно
сразу переходить к синтезу. Подробности установки: docs/DEPLOY.md.

## Этапы работы

1. **Классы** — плоские группы и классы (звуковые метки). Класс может быть без
   группы — тогда он не участвует в выборке.
2. **Записи и разметка** — наборы папок, WAV/CSV, волна, регионы, интервалы,
   авто-разметка, отмена. Рабочая разметка хранится в `annotations/` проекта.
3. **Выборка** — комнаты, смеси **групп**, наложение, доли обучение/проверка/
   экзамен, отчёт покрытия. Сначала добавляются смеси, затем собирается план.
4. **Синтез** — таблица плана с галочками готовности, параметры движка
   (включая шаг событий), фоновый рендер, многоканальные WAV и покадровые CSV.
   Выходных файлов на сцену ровно два: `.wav` и `.csv`.
5. **Экспорт** — ZIP датасета с рендерами, разложенными по `train/val/test`.

## Выходные данные синтеза

    renders/<движок>/<train|val|test>/sc_XXXX.wav  — многоканальный WAV (PCM 16 бит)
    renders/<движок>/<train|val|test>/sc_XXXX.csv  — только звучащие источники:
                                                     t, class, representative, snr_db,
                                                     azimuth, elevation, distance, x, y, z

- Время `t` отсчитывается от начала синтеза сцены (0).
- Колонки `active` нет: строки пишутся только пока источник звучит.
- У каждого источника свой `snr_db` относительно фонового шума.
- Микрофонный массив размещается в случайной точке комнаты (`mic_anchor`);
  массив можно задать вручную (пресеты и свои массивы).
- Движение источника: стоячее, прямолинейное, криволинейное.

## Форматы CSV обмена

    taxonomy.csv         class_id,name,aliases
    representatives.csv  representative_id,name,class_id,weight,gain_db,license,note
    recordings.csv       recording_id,file,collection_id,duration_s,sample_rate,license,note
    markings.csv         recording_id,representative_id,label,onset,offset,confidence,source,note

Время в секундах, углы в градусах, расстояния в метрах.

## Синтез и движки

Доступность движков зависит от установленных пакетов:

- `ism_custom` — встроенный CPU-движок (numpy), доступен всегда;
- `pyroom` — pyroomacoustics (CPU), входит в `requirements.txt`;
- `gpurir` — опционально, нужен пакет gpuRIR и CUDA;
- `ism_custom_gpu` — опционально, нужен cupy и CUDA.

Недоступные движки остаются в списке с причиной, а не исчезают молча.

## Хранение

Проект — папка с `project.json`, `assets/`, `annotations/`, `exports/`,
`backups/`, `.acustic/`. Запись `project.json` атомарная, хранятся 5 резервных
копий.

## Проверка

    python check_env.py
    python -m unittest discover -s tests -v

## Структура

    acustic/          приложение (model, io, audio, sampling, synth, ui)
    core/ scene/ precomputation/ ism_custom/ simulators/ utils/
    demo_assets/      встроенный пример «Образцы» (WAV + CSV)
    packaging/        spec-файл и скрипты сборки PyInstaller
    docs/             STRUCTURE.md, DEPLOY.md, ALGORITHM_ANALYSIS.md
    tests/            юнит-тесты
    tools/            сравнение движков и воспроизводимый анализ алгоритмов

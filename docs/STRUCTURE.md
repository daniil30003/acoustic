# Структура репозитория

    acustic/            приложение
      qt.py             единая точка импорта Qt (PySide6/PySide2)
      app.py            запуск окна и обязательный выбор проекта при старте
      demo.py           встроенный демо-пример «Образцы»
      model/
        schema.py       модель данных (плоские группы, классы, сценарии, SynthSpec)
        json_store.py   чтение/запись project.json, резервные копии
        project.py      контроллер проекта, undo/redo, импорт/экспорт CSV
      io/
        csvio.py        чтение и запись CSV, кодировки
        validate.py     проверки и применение CSV
        sidecar.py      импорт/экспорт разметки рядом с WAV
        annotations.py  рабочая разметка проекта в annotations/
        originals.py    снимки исходной разметки
        exporter.py     сборка ZIP датасета
      audio/            чтение WAV, peaks, авто-интервалы, плеер
      sampling/
        plan.py         генерация плана сцен (смеси групп, комнаты, сплиты)
        space.py        комнаты и T60
        coverage.py     текстовый отчёт покрытия
      synth/
        render.py       рендер сцены, события, индекс scenes.csv/dataset.json
        engines.py      реестр движков через адаптеры simulators/
        arrays.py       микрофонные массивы и пресеты
        wavwrite.py     запись многоканального WAV
      ui/
        main_window.py  главное окно, стартовый диалог, блокировки
        tree.py         вкладка «Классы» (плоские группы)
        marking.py      вкладка «Записи и разметка»
        waveform.py, lanes.py, hittest.py, overview.py — волна и дорожки
        sampling.py     вкладка «Выборка» (смеси групп, доли, план)
        synth.py        вкладка «Синтез» (таблица плана с галочками, рендер)
        export.py       вкладка «Экспорт»
        mapping.py, dialogs.py, array_dialog.py, volume.py, theme.py, icons.py

    core/ scene/ precomputation/ ism_custom/ simulators/ utils/
                        код синтеза и адаптеры движков
    demo_assets/        WAV/CSV встроенного примера «Образцы»
    docs/               STRUCTURE.md, DEPLOY.md, ALGORITHM_ANALYSIS.md
    packaging/          spec-файл и скрипты сборки PyInstaller
    tests/              юнит-тесты и регрессии
    tools/              сравнение, замеры и анализ алгоритмов

Папки синтеза оставлены в корне, потому что код импортирует их как
`core.types`, `scene.room`, `precomputation.precomputer`.

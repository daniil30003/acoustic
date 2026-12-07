# Структура репозитория

    acustic/            приложение
      qt.py             единая точка импорта Qt (PySide6 или PySide2)
      app.py            запуск окна
      model/
        schema.py       модель данных и значения по умолчанию
        json_store.py   чтение/запись project.json, резервные копии
        project.py      контроллер проекта, импорт/экспорт CSV
      io/
        csvio.py        чтение и запись CSV
        validate.py     проверки с понятными сообщениями
      ui/
        main_window.py  главное окно
        dialogs.py      отчёт о проверке

    core/               существующий код синтеза, без изменений
    scene/
    precomputation/
    ism_custom/
    simulators/
    tracing/
    utils/

    tests/              тесты
    assets/             аудио проекта по умолчанию
    exports/            выгрузки по умолчанию
    _archive_*/         старые скрипты и результаты прогонов

Папки синтеза оставлены в корне, потому что существующий код импортирует их
как `core.types`, `scene.room`, `precomputation.precomputer`. Перенос внутрь
пакета сломал бы эти импорты.

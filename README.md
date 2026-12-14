# Markdown / Parallel Editor

Два Qt-приложения (PySide6) в одном репозитории с общим набором модулей:

- **Markdown Editor** — однопанельный редактор Markdown.
- **Parallel Editor** — две синхронизированные панели (оригинал / перевод)
  с проверкой структуры.

Оба используют единый пакет [`common/`](common) — общие редактор, подсветку,
оглавление, поиск/замену, метаданные, экспорт, темы и работу с настройками.

Запуск пока раздельный, через два тонких entry-скрипта:
[`md_editor.py`](md_editor.py) и [`parallel_editor.py`](parallel_editor.py).

## Возможности

Общее (пакет `common/`):

- Редактор Markdown с подсветкой, нумерацией строк, управлением шрифтом.
- Панель оглавления с переходом по заголовкам.
- Поиск и замена (в двухпанельном режиме — по активной панели или обеим).
- Диалог метаданных (заголовок, автор, теги, язык).
- Экспорт в PDF (одна колонка или таблица «оригинал/перевод»,
  интерлинейный вариант) и EPUB.
- Светлая и тёмная темы.
- Запоминание позиций курсора в файлах и список недавних файлов.

Markdown Editor дополнительно: коррекция текста, статусбар со статистикой
(слова, символы, время чтения), привязка `.bnf`-словаря.

Parallel Editor дополнительно: синхронизация прокрутки и параграфов между
панелями, проверка соответствия структуры оригинала и перевода, открытие
текущего файла в браузере-переводчике (Chrome / Яндекс).

## Структура

```
md_editor.py            # запуск Markdown Editor
parallel_editor.py      # запуск Parallel Editor
structure_checker.py    # проверка структуры (используется Parallel Editor)
structure_panel.py      # панель проблем структуры
common/                 # общие модули
    app.py                  # QApplication с обработкой QFileOpenEvent
    bnf.py                  # загрузка/сохранение .bnf
    collapsible_widget.py   # сворачиваемые секции сайдбара
    editor.py               # CodeEditor (общий редактор Markdown)
    export.py               # экспорт в PDF / EPUB
    file_positions.py       # сохранение позиций в файлах
    find_replace.py         # диалог поиска и замены
    highlighter.py          # подсветка Markdown
    metadata.py             # диалог метаданных
    number_bar.py           # колонка номеров строк
    outline.py              # панель оглавления
    recent_files.py         # список недавних файлов
    settings_dialog.py      # выбор размера шрифта
    text_corrector.py       # нормализация текста
    theme.py                # применение светлой/тёмной темы
icon/                   # иконки приложений
sample/, example*.md    # примеры
```

Настройки каждого приложения хранятся в отдельных namespace `QSettings`
(`MarkdownEditor` и `Paralline`), поэтому они не конфликтуют.

## Установка

```bash
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

## Запуск

```bash
.venv/bin/python md_editor.py [файл.md]
.venv/bin/python parallel_editor.py [файл.md]
```

Если указан файл, он открывается при старте.

## Сборка

Сборка через PyInstaller. По умолчанию — onedir; `--onefile` — один файл.

```bash
.venv/bin/python -m pip install -r requirements-build.txt

.venv/bin/python build.py --app md          # Markdown Editor -> dist/MDEditor
.venv/bin/python build.py --app parallel    # Parallel Editor -> dist/ParallelEditor
```

Скрипт установки в `~/bin` (Linux):

```bash
./build.sh md         # -> /home/nikolay/bin/md_editor_qt
./build.sh parallel   # -> /home/nikolay/bin/paraline_qt
```

## Справка по CLI сборки

```
python build.py --app {md,parallel} [--onefile] [--no-clean]
```

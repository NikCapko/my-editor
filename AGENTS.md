# AGENTS.md

Правила для агентов и контрибьюторов в этом репозитории.

## Что это

Три настольных Qt-приложения (PySide6) в одном репозитории:

- **Markdown Editor** — однопанельный редактор Markdown (`md_editor.py`).
- **Parallel Editor** — две синхронизированные панели «оригинал / перевод»
  с проверкой структуры (`parallel_editor.py`).
- **Metadata Editor** — отдельный редактор метаданных `.bnf`
  (`metadata_editor.py`), переиспользует `MetadataDialog`.

Общая логика живёт в пакете `common/`. Entry-скрипты — тонкие: разметка окна,
меню, связывание сигналов. Всё переиспользуемое идёт в `common/`.

Типичные задачи: правка поведения редактора, подсветки, оглавления, экспорта,
синхронизации панелей и проверки структуры.

## Быстрый старт

```bash
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt

.venv/bin/python md_editor.py [файл.md]
.venv/bin/python parallel_editor.py [файл.en.md | файл.ru.md]
```

Зависимости времени выполнения: `PySide6`, `reportlab`, `EbookLib`.
Сборка: `pyinstaller` из `requirements-build.txt`.

## Проверки перед сдачей работы

Автотестов и настроенных линтеров в репозитории нет. Минимальный набор:

```bash
# 1. Синтаксис всех модулей
.venv/bin/python -m compileall -q common md_editor.py parallel_editor.py \
    structure_checker.py structure_panel.py build.py

# 2. Приложение стартует без дисплея (headless) — проверка импортов и конструктора окна
QT_QPA_PLATFORM=offscreen timeout 8 .venv/bin/python md_editor.py
QT_QPA_PLATFORM=offscreen timeout 8 .venv/bin/python parallel_editor.py
```

`timeout` завершит процесс по времени — это ожидаемо и означает успешный старт.
Строки `This plugin does not support propagateSizeHints()` в offscreen-режиме
нормальны. Реальный GUI в headless-окружении не проверяется: изменения в
отрисовке и раскладке проверяйте запуском на рабочем столе.

Сборку проверяйте только если задача её касается (она долгая):

```bash
.venv/bin/python build.py --app md        # или --app parallel
```

## Структура

```
md_editor.py            entry: Markdown Editor (class MarkdownEditor)
parallel_editor.py      entry: Parallel Editor (class ParallelEditor)
metadata_editor.py      entry: Metadata Editor (правка .bnf)
structure_checker.py    разбор markdown на абзацы и поиск расхождений
structure_panel.py      виджет-список проблем структуры
desktop/                .desktop-ярлыки и MIME-тип application/x-bnf
common/
    app.py                  QApplication с обработкой QFileOpenEvent (macOS)
    editor.py               CodeEditor: QPlainTextEdit + клавиатурные команды
    highlighter.py          MarkdownHighlighter (QSyntaxHighlighter)
    number_bar.py           NumberBar: колонка номеров строк
    outline.py              HeadingOutline: оглавление
    find_replace.py         FindReplaceDialog
    metadata.py             MetadataDialog, DEFAULT_BNF, работа с тегами
    bnf.py                  чтение/запись .bnf (JSON-метаданные книги)
    export.py               экспорт в PDF (reportlab) и EPUB (EbookLib)
    file_positions.py       позиции курсора/скролла в QSettings
    recent_files.py         список недавних файлов
    collapsible_widget.py   сворачиваемые секции сайдбара
    settings_dialog.py      диалог размера шрифта
    text_corrector.py       нормализация markdown (REPLACEMENTS + regex)
    theme.py                apply_app_theme: палитра + QSS
build.py                сборка через PyInstaller (--app md|parallel|meta)
build.sh                сборка + установка бинарника в ~/bin
install.sh              установка приложений, ярлыков и ассоциаций (XDG)
```

Разделение ответственности: `common/` ничего не знает о конкретном окне;
если модулю нужен доступ к окну, он принимает его через параметр или сигнал.

## Стиль кода

Следуйте существующему стилю — он однороден:

- В каждом модуле: docstring модуля **на русском**, затем
  `from __future__ import annotations`.
- Полные аннотации типов в сигнатурах (`def save(self, positions: dict) -> None:`,
  `Path | str | None`), приватные методы и поля — с подчёркиванием.
- Комментарии и docstring'и **на русском**; в docstring'ах reST-стиль:
  ```rst
  """Краткое описание.

  Подробности, ссылки на ``common.editor.CodeEditor``. Запуск::

      python md_editor.py [файл.md]
  """
  ```
- Импорты: стандартная библиотека → `PySide6` (сгруппированы `QtCore`,
  `QtGui`, `QtWidgets`) → локальные модули. Внутри проекта — абсолютные
  импорты `from common.editor import CodeEditor`; относительные (`from .metadata
  import ...`) только внутри `common/`.
- Члены Qt-перечислений — полным путём: `Qt.AlignmentFlag.AlignRight`,
  `Qt.Key.Key_Up`, `QPalette.ColorRole.Window`. Короткие формы Qt5 не использовать.
- Отступ 4 пробела, длина строки — ориентир **88 символов** (в файле допускается
  немного длиннее, если это длинная строка меню, сообщения или QSS).
- Тяжёлые зависимости импортируются **лениво, внутри функции** (`reportlab` в
  `export.py`), чтобы запуск приложения не тянул экспорт.
- Ошибки пользователю — через `QMessageBox` на русском; исключения не глушить
  без причины.

## Настройки (QSettings)

- Namespace задаётся в `main()` каждого entry-скрипта и **разный** у приложений:
  `MarkdownEditor` и `Paralline`. Не меняйте — иначе у пользователей слетят настройки.
- Ключи плоские, с префиксом `ui/`: `ui/theme`, `ui/font_size`, имена файлов и
  позиции — через `FilePositions` / `RecentFiles`.
- При чтении из QSettings всегда указывайте тип, иначе PySide6 вернёт строку:
  `QSettings().value(f"ui/{key}_expanded", True, type=bool)`,
  `QSettings().value("ui/font_size", 11, type=int)`.

## Темы

`common.theme.apply_app_theme(theme)` задаёт `Fusion`, палитру и QSS **и сам
сохраняет** выбор в `ui/theme`. Кастомные виджеты (`CodeEditor`,
`HeadingOutline`, `NumberBar`, `CollapsibleWidget`, `StructurePanel`,
`MarkdownHighlighter`) тему не читают — окно обязано вызвать у них
`set_theme(theme)` в своём `apply_theme`. Добавили новый кастомный виджет с
отрисовкой — добавьте ему `set_theme` и вызовите его из окна, иначе в тёмной
теме он останется светлым.

## Предметная область

- Пара файлов перевода: `<база>.en.md` (оригинал) и `<база>.ru.md` (перевод).
  Открытие любого из них поднимает пару; `current_file_base` — путь без суффикса.
- `.bnf` — JSON-метаданные книги (заголовок, автор, теги, язык), схема в
  `DEFAULT_BNF` (`common/metadata.py`); `load_bnf` возвращает значение по
  умолчанию при любой ошибке.
- Проверка структуры (`structure_checker.StructureChecker`) сравнивает абзацы
  парами и даёт проблемы трёх типов: пустой абзац, рассинхрон числа абзацев,
  расхождение длины больше `LENGTH_THRESHOLD = 0.3`. Проверка идёт в отдельном
  `QThread` (`StructureCheckThread`), не блокируйте GUI-поток.
- Горячие клавиши: `Ctrl+M` — метаданные, `Ctrl+R` — замена,
  `Ctrl+Alt+L` — нормализация текста. Добавляя действие, сохраняйте эти биндинги.

## Подводные камни

- Программные правки текста (нормализация, замена, форматирование) вызывают
  `textChanged` и перестраивают оглавление/проверку. Перестройки в окнах
  отложены `QTimer` с `setSingleShot(True)` и задержкой 300–500 мс — не
  превращайте их в синхронные вызовы.
- Позиции курсора и скролла восстанавливаются флагом `_restoring_positions`;
  сохраняйте позиции только когда он `False`.
- Внешние изменения файлов отслеживает `QFileSystemWatcher` + debounce-таймер с
  отпечатком содержимого (`hashlib`). При правке логики сохранения не ломайте
  пару «отпечаток ↔ watcher», иначе появятся ложные диалоги о перезаписи.
- Оба entry-скрипта используют `FileOpenApplication` и должны вызвать
  `app.set_window(window)`, иначе открытие файла из Finder потеряется.
- `QSettings` пишется на диск с задержкой; тесты и проверки не должны
  полагаться на мгновенную персистентность.
- `master` — основная ветка. Файлы `example*.md` в корне не отслеживаются git
  (рабочие копии примеров) — не добавляйте их в коммиты без просьбы.

## Git

История — Conventional Commits, коротко и по-русски или по-английски:
`feat: add build.sh to compile and install binaries`,
`fix: specify type=bool in QSettings value calls`.

Один коммит — одно логическое изменение. Не смешивайте рефакторинг с
поведенческими правками и не форматируйте файлы, которых задача не касается.

#!/usr/bin/env python3
"""Metadata Editor — отдельное приложение для правки метаданных книги (.bnf).

Переиспользует ``common.metadata.MetadataDialog``: открывает ``.bnf`` (или
``.md``/``.en.md``/``.ru.md``, для которых берётся соседний ``.bnf``), даёт
отредактировать поля и сохраняет изменения обратно. Рассчитан на запуск через
файловую ассоциацию ОС (``metadata_editor %f``).

Запуск::

    python metadata_editor.py [файл.bnf | файл.md]
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, QTimer
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox

from common.app import FileOpenApplication
from common.bnf import load_bnf, save_bnf
from common.metadata import MetadataDialog
from common.theme import apply_app_theme

_MD_SUFFIXES = (".en.md", ".ru.md", ".markdown", ".md")


def _resolve_bnf_path(path: Path) -> Path:
    """Получить путь к ``.bnf`` для ``.bnf``/``.md``-файла.

    ``book.bnf`` → ``book.bnf``; ``book.md`` → ``book.bnf``;
    ``book.en.md`` → ``book.bnf``.
    """
    name = path.name
    lower = name.lower()
    if lower.endswith(".bnf"):
        return path
    for suffix in _MD_SUFFIXES:
        if lower.endswith(suffix):
            return path.with_name(name[: -len(suffix)] + ".bnf")
    return path.with_name(name + ".bnf")


def _infer_lang(path: Path) -> str:
    """Определить язык по суффиксу имени файла (``.en.md`` / ``.ru.md``)."""
    lower = path.name.lower()
    if lower.endswith(".en.md"):
        return "en"
    if lower.endswith(".ru.md"):
        return "ru"
    return ""


def _detect_theme() -> str:
    """Тема приложения: своя, затем тема редакторов (общая палитра)."""
    own = QSettings().value("ui/theme", "", type=str)
    if own in ("light", "dark"):
        return own
    for org, name in (("MarkdownEditor", "MarkdownEditor"), ("Paralline", "Paralline")):
        value = QSettings(org, name).value("ui/theme", "", type=str)
        if value in ("light", "dark"):
            return value
    return "light"


class MetadataEditor(QObject):
    """Контроллер: открывает ``MetadataDialog`` для выбранного файла."""

    def __init__(self, app: FileOpenApplication, theme: str):
        super().__init__()
        self._app = app
        self._theme = theme
        self._dialogs: list[MetadataDialog] = []

    def choose_file(self) -> None:
        """Спросить файл, если приложение запущено без аргументов."""
        file_path, _ = QFileDialog.getOpenFileName(
            None,
            "Открыть метаданные",
            "",
            "Метаданные (*.bnf *.md *.en.md *.ru.md);;Все файлы (*)",
        )
        if not file_path:
            self._app.quit()
            return
        self.open_path(file_path)

    def open_path(self, file_path: str) -> None:
        """Открыть диалог метаданных для файла (из аргументов или ОС)."""
        if not file_path:
            return

        source = Path(file_path).expanduser()
        bnf_path = _resolve_bnf_path(source)
        if not source.exists() and not bnf_path.exists():
            QMessageBox.warning(
                None,
                "Файл не найден",
                f"Не удалось открыть файл:\n{file_path}",
            )
            if not self._dialogs:
                self._app.quit()
            return

        data = load_bnf(bnf_path)
        lang = str(data.get("lang") or _infer_lang(source) or "ru")

        dialog = MetadataDialog(
            None,
            data=data,
            path=str(bnf_path),
            file_base_name=bnf_path.name,
            default_lang=lang,
            show_orig_name=True,
            theme=self._theme,
        )
        dialog.setWindowTitle(f"Метаданные: {bnf_path.name}")
        self._dialogs.append(dialog)
        dialog.finished.connect(
            lambda result, d=dialog, p=bnf_path: self._on_finished(d, p, result)
        )
        dialog.show()

    def _on_finished(
        self, dialog: MetadataDialog, bnf_path: Path, result: int
    ) -> None:
        """Сохранить ``.bnf`` при подтверждении и закрыть диалог."""
        accepted = result == QDialog.DialogCode.Accepted
        if accepted:
            try:
                save_bnf(bnf_path, dialog.result_data())
            except Exception as exc:
                QMessageBox.critical(
                    None,
                    "Ошибка",
                    f"Не удалось сохранить .bnf:\n{exc}",
                )
        if dialog in self._dialogs:
            self._dialogs.remove(dialog)
        dialog.deleteLater()
        if not self._dialogs:
            self._app.quit()


def main() -> None:
    app = FileOpenApplication(sys.argv)
    app.setStyle("Fusion")
    app.setOrganizationName("Paralline")
    app.setApplicationName("MetadataEditor")

    theme = _detect_theme()
    apply_app_theme(theme)

    editor = MetadataEditor(app, theme)
    app.set_window(editor)

    file_args = [arg for arg in sys.argv[1:] if not arg.startswith("-")]
    if file_args:
        editor.open_path(file_args[0])
    else:
        # Диалог выбора открываем уже внутри цикла событий.
        QTimer.singleShot(0, editor.choose_file)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()

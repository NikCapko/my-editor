"""Список недавних файлов и наполнение меню «Недавние файлы»."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QMessageBox


class RecentFiles:
    """Управляет списком недавних файлов в QSettings и соответствующим меню.

    ``on_open`` вызывается с путём при выборе файла.
    ``on_forget_positions`` (необязательно) вызывается при удалении
    несуществующего файла, чтобы очистить сохранённые позиции.
    """

    MAX_FILES = 10
    KEY = "recent_files"

    def __init__(
        self,
        on_open,
        on_forget_positions=None,
        on_clear_positions=None,
        parent=None,
    ):
        self._on_open = on_open
        self._on_forget_positions = on_forget_positions
        self._on_clear_positions = on_clear_positions
        self._parent = parent
        self._menu = None

    # --- Хранилище ----------------------------------------------------

    def load(self) -> list[str]:
        files = QSettings().value(self.KEY, [])
        if not isinstance(files, list):
            files = []
        return [str(f) for f in files]

    def save(self, files: list[str]) -> None:
        QSettings().setValue(self.KEY, list(files))

    def add(self, path: str) -> None:
        """Добавить файл в начало списка без дубликатов."""
        if not path:
            return
        files = [f for f in self.load() if f != path]
        files.insert(0, path)
        self.save(files[: self.MAX_FILES])
        self.refresh_menu()

    def clear(self) -> None:
        self.save([])
        if self._on_clear_positions is not None:
            self._on_clear_positions()
        elif self._on_forget_positions is not None:
            self._on_forget_positions([])
        self.refresh_menu()

    # --- Меню ---------------------------------------------------------

    def attach_menu(self, menu) -> None:
        self._menu = menu
        self.refresh_menu()

    def refresh_menu(self) -> None:
        if self._menu is None:
            return
        self._menu.clear()
        files = self.load()

        if not files:
            empty_action = self._menu.addAction("(пусто)")
            empty_action.setEnabled(False)
            return

        for path in files:
            name = Path(path).name
            action = self._menu.addAction(name)
            action.setToolTip(path)
            action.triggered.connect(
                lambda checked=False, p=path: self.open_recent(p)
            )

        self._menu.addSeparator()
        clear_action = self._menu.addAction("Очистить список")
        clear_action.triggered.connect(self.clear)

    def open_recent(self, path: str) -> None:
        """Открыть файл из списка; предложить убрать отсутствующий."""
        p = Path(path)
        if not p.exists():
            reply = QMessageBox.warning(
                self._parent,
                "Файл не найден",
                f"Файл не существует:\n{path}\n\nУдалить его из списка недавних?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.Yes:
                self.save([f for f in self.load() if f != path])
                if self._on_forget_positions is not None:
                    self._on_forget_positions([path])
                self.refresh_menu()
            return
        self._on_open(path)

"""QApplication с поддержкой открытия файлов из Finder (macOS)."""

from __future__ import annotations

from PySide6.QtGui import QFileOpenEvent
from PySide6.QtWidgets import QApplication


class FileOpenApplication(QApplication):
    """Приложение, принимающее файлы, открытые через ассоциации ОС.

    Окно должно реализовать ``open_path(path)`` и быть передано в
    :meth:`set_window` после создания.
    """

    def __init__(self, argv: list[str]):
        super().__init__(argv)
        self._window = None
        self._pending_files: list[str] = []

    def set_window(self, window) -> None:
        self._window = window
        pending, self._pending_files = self._pending_files, []
        for path in pending:
            window.open_path(path)

    def event(self, event) -> bool:
        if isinstance(event, QFileOpenEvent):
            path = event.file()
            if path:
                if self._window is None:
                    self._pending_files.append(path)
                else:
                    self._window.open_path(path)
            return True
        return super().event(event)

"""Сохранение позиций курсора/скролла по путям файлов в QSettings."""

from __future__ import annotations

from PySide6.QtCore import QSettings


class FilePositions:
    """Хранилище позиций ``{path: {"pos", "scroll", "y"}}`` в QSettings."""

    MAX_ENTRIES = 200
    KEY = "file_positions"

    def __init__(self, settings: QSettings | None = None):
        self._settings = settings

    @property
    def settings(self) -> QSettings:
        return self._settings or QSettings()

    def load(self) -> dict:
        """Загрузить сохранённые позиции по путям файлов."""
        data = self.settings.value(self.KEY, {}) or {}
        return dict(data) if isinstance(data, dict) else {}

    def save(self, positions: dict) -> None:
        """Сохранить весь словарь позиций."""
        self.settings.setValue(self.KEY, positions)

    def update(self, updates: dict) -> None:
        """Влить новые позиции, перенеся их в конец и обрезав старые."""
        if not updates:
            return
        positions = self.load()
        for path in updates:
            positions.pop(path, None)
        positions.update(updates)
        if len(positions) > self.MAX_ENTRIES:
            for path in list(positions)[: len(positions) - self.MAX_ENTRIES]:
                positions.pop(path, None)
        self.save(positions)

    def forget(self, paths) -> None:
        """Удалить позиции для указанных путей."""
        positions = self.load()
        removed = False
        for path in paths:
            if path and str(path) in positions:
                positions.pop(str(path), None)
                removed = True
        if removed:
            self.save(positions)

    def clear(self) -> None:
        self.save({})

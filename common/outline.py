"""Боковой список заголовков Markdown для навигации."""

from __future__ import annotations

import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QListWidget,
    QListWidgetItem,
    QSizePolicy,
)


class HeadingOutline(QListWidget):
    """Боковой список markdown-заголовков (# … ######) для навигации."""

    heading_activated = Signal(int)  # позиция в документе

    _ATX_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.MULTILINE)
    _BOLD_HEADING_RE = re.compile(
        r"^(?<!\*)\*\*(?!\*)(?P<bold_text>.+?)(?<!\*)\*\*(?!\*)$", re.MULTILINE
    )

    def __init__(self, side: str = "left", width: int = 250, parent=None):
        super().__init__(parent)
        self._side = side  # left | right — только для стиля
        self._headings: list[tuple[int, int, str]] = []  # (pos, level, title)
        self._updating = False
        self._width = width
        self.setMinimumWidth(width)
        self.setMaximumWidth(width)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        self._theme = "light"
        self._apply_theme()
        self.itemClicked.connect(self._on_item_clicked)

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self._apply_theme()

    def _apply_theme(self) -> None:
        if self._theme == "dark":
            self.setStyleSheet(
                """
                QListWidget {
                    background: #252526;
                    border: 1px solid #3c3c3c;
                    font-size: 12px;
                    outline: none;
                }
                QListWidget::item {
                    padding: 3px 6px;
                    color: #cccccc;
                }
                QListWidget::item:selected {
                    background: #094771;
                    color: white;
                }
                """
            )
        else:
            self.setStyleSheet(
                """
                QListWidget {
                    background: #fafafa;
                    border: 1px solid #e0e0e0;
                    font-size: 12px;
                    outline: none;
                }
                QListWidget::item {
                    padding: 3px 6px;
                    color: #333;
                }
                QListWidget::item:selected {
                    background: #1a73e8;
                    color: white;
                }
                """
            )

    def heading_count(self) -> int:
        """Количество заголовков в текущем оглавлении."""
        return len(self._headings)

    def rebuild(self, text: str) -> None:
        """Пересобрать список заголовков из текста документа."""
        new_headings: list[tuple[int, int, str]] = []

        def _iter_headings(text):
            for m in self._ATX_HEADING_RE.finditer(text):
                yield m.start(), len(m.group(1)), m.group(2)
            for m in self._BOLD_HEADING_RE.finditer(text):
                yield m.start(), 4, m.group(1)

        for pos, level, title in sorted(_iter_headings(text), key=lambda t: t[0]):
            title = title.strip()
            title = re.sub(r"\*\*(.+?)\*\*", r"\1", title)
            title = re.sub(r"`([^`]+)`", r"\1", title)
            new_headings.append((pos, level, title))

        # Сравнить с предыдущими заголовками
        if new_headings == self._headings:
            return

        # Запомнить текущий выбранный элемент (по позиции в документе)
        selected_pos = None
        current_item = self.currentItem()
        if current_item is not None:
            selected_pos = current_item.data(Qt.ItemDataRole.UserRole)

        # Пересобрать список
        self._updating = True
        self.clear()
        self._headings = new_headings

        for pos, level, title in self._headings:
            indent = "    " * (level - 2)
            item = QListWidgetItem(f"{indent}{title}")
            item.setData(Qt.ItemDataRole.UserRole, pos)
            item.setToolTip(title)
            self.addItem(item)

        # Восстановить выбор
        if selected_pos is not None:
            best_idx = -1
            best_diff = float("inf")
            for i, (hpos, _level, _title) in enumerate(self._headings):
                diff = abs(hpos - selected_pos)
                if diff < best_diff:
                    best_diff = diff
                    best_idx = i

            if best_idx >= 0:
                self.setCurrentRow(best_idx)
                item = self.item(best_idx)
                if item is not None:
                    # Центрировать элемент
                    self.scrollToItem(
                        item, QAbstractItemView.ScrollHint.PositionAtCenter
                    )

        self._updating = False

    def highlight_for_position(self, pos: int) -> None:
        """Подсветить заголовок, в чьей зоне находится курсор."""
        if not self._headings:
            self.clearSelection()
            return
        active = -1
        for i, (hpos, _level, _title) in enumerate(self._headings):
            if hpos <= pos:
                active = i
            else:
                break
        self._updating = True
        if active < 0:
            self.clearSelection()
        else:
            self.setCurrentRow(active)
            item = self.item(active)
            if item is not None:
                # Центрировать элемент, если он не виден в viewport
                index = self.indexFromItem(item)
                item_rect = self.visualRect(index)
                viewport_rect = self.viewport().rect()
                is_visible = (
                    item_rect.top() >= viewport_rect.top()
                    and item_rect.bottom() <= viewport_rect.bottom()
                )
                if not is_visible:
                    self.scrollToItem(
                        item, QAbstractItemView.ScrollHint.PositionAtCenter
                    )

        self._updating = False

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        if self._updating:
            return
        pos = item.data(Qt.ItemDataRole.UserRole)
        if pos is not None:
            self.heading_activated.emit(int(pos))

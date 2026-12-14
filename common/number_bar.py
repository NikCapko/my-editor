"""Панель номеров строк для CodeEditor."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

if TYPE_CHECKING:
    from common.editor import CodeEditor


class NumberBar(QWidget):
    """Панель номеров строк."""

    def __init__(self, editor: CodeEditor):
        super().__init__(editor)
        self.editor = editor
        self._theme = "light"
        self._apply_theme()

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self._apply_theme()

    def _apply_theme(self) -> None:
        if self._theme == "dark":
            self.setStyleSheet("background-color: #252526;")
        else:
            self.setStyleSheet("background-color: #f0f0f0;")
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        if self._theme == "dark":
            bg = QColor("#252526")
            fg = QColor("#858585")
        else:
            bg = QColor("#f0f0f0")
            fg = QColor("#888888")
        painter.fillRect(event.rect(), bg)
        painter.setFont(self.editor.font())
        painter.setPen(fg)

        block = self.editor.firstVisibleBlock()
        offset = self.editor.contentOffset()
        block_rect = self.editor.blockBoundingGeometry(block).translated(offset)
        top = int(block_rect.top())
        line_height = self.editor.fontMetrics().height()
        block_number = block.blockNumber() + 1

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and top + line_height >= event.rect().top():
                painter.drawText(
                    0,
                    top,
                    self.width() - 4,
                    line_height,
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    str(block_number),
                )
            block = block.next()
            if block.isValid():
                block_rect = self.editor.blockBoundingGeometry(block).translated(offset)
                top = int(block_rect.top())
            block_number += 1

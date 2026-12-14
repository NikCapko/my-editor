"""Подсветка синтаксиса Markdown с дебаунсом активной строки."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QSyntaxHighlighter,
    QTextCharFormat,
)

if TYPE_CHECKING:
    from common.editor import CodeEditor


class MarkdownHighlighter(QSyntaxHighlighter):
    def __init__(self, editor: CodeEditor):
        super().__init__(editor.document())
        self.editor = editor
        self._prev_active_block = -1
        self._busy = False

        base_pt = self.editor.font().pointSize() or 11
        self._heading_deltas = {1: 8, 2: 6, 3: 4, 4: 2, 5: 1, 6: 0}
        self.heading_fmts = {}
        for level, delta in self._heading_deltas.items():
            fmt = QTextCharFormat()
            fmt.setFontWeight(QFont.Weight.Bold)
            fmt.setFontPointSize(base_pt + delta)
            self.heading_fmts[level] = fmt

        self.bold_italic_fmt = QTextCharFormat()
        self.bold_italic_fmt.setFontWeight(QFont.Weight.Bold)
        self.bold_italic_fmt.setFontItalic(True)

        self.bold_fmt = QTextCharFormat()
        self.bold_fmt.setFontWeight(QFont.Weight.Bold)

        self.italic_fmt = QTextCharFormat()
        self.italic_fmt.setFontItalic(True)

        self.code_fmt = QTextCharFormat()
        self.code_fmt.setFontFamily("Consolas")

        self.link_fmt = QTextCharFormat()
        self.link_fmt.setUnderlineStyle(QTextCharFormat.UnderlineStyle.SingleUnderline)

        self.active_fmt = QTextCharFormat()

        self.rules = [
            (re.compile(r"^#{1,6}\s.+$"), "heading"),
            (re.compile(r"\*\*\*(.+?)\*\*\*"), "bold_italic"),
            (re.compile(r"\*\*(.+?)\*\*"), "bold"),
            (re.compile(r"(?<!\*)\*([^*]+?)\*(?!\*)"), "italic"),
            (re.compile(r"`([^`]+)`"), "code"),
            (re.compile(r"\[([^\]]+)\]\(([^)]+)\)"), "link"),
        ]
        self._theme = "light"
        self._apply_theme_colors()

        # Подключаем сигналы перемещения курсора
        self.editor.cursorPositionChanged.connect(self._schedule_update)
        self.editor.selectionChanged.connect(self._schedule_update)

        # Таймер для дебаунса — сгруппирует частые вызовы
        self._update_timer = QTimer()
        self._update_timer.setSingleShot(True)
        self._update_timer.timeout.connect(self._on_cursor_moved)

    def _schedule_update(self):
        """Откладывает обновление на 100мс для дебаунса."""
        self._update_timer.start(100)

    def _on_cursor_moved(self):
        """Перерисовываем старый и новый активные блоки."""
        if self._busy:
            return

        self._busy = True
        try:
            new_block = self.editor.textCursor().blockNumber()

            if new_block != self._prev_active_block:
                doc = self.document()

                # Перерисовываем старый активный блок (чтобы убрать выделение)
                if self._prev_active_block >= 0:
                    old_block = doc.findBlockByNumber(self._prev_active_block)
                    if old_block.isValid():
                        self.rehighlightBlock(old_block)

                # Перерисовываем новый активный блок (чтобы добавить выделение)
                new_qblock = doc.findBlockByNumber(new_block)
                if new_qblock.isValid():
                    self.rehighlightBlock(new_qblock)

                self._prev_active_block = new_block
        finally:
            self._busy = False

    def refresh_active_block(self) -> None:
        """Принудительно перерисовать активную строку после замены текста.

        После setPlainText форматирование сбрасывается, а номер блока может
        остаться прежним — тогда обычный обработчик не перерисует строку.
        """
        self._update_timer.stop()
        new_block = self.editor.textCursor().blockNumber()
        doc = self.document()
        for number in {self._prev_active_block, new_block}:
            if number < 0:
                continue
            block = doc.findBlockByNumber(number)
            if block.isValid():
                self.rehighlightBlock(block)
        self._prev_active_block = new_block

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self._apply_theme_colors()
        self.rehighlight()

    def set_base_font_size(self, size: int) -> None:
        for level, delta in self._heading_deltas.items():
            self.heading_fmts[level].setFontPointSize(size + delta)
        self.rehighlight()

    def _apply_theme_colors(self) -> None:
        if self._theme == "dark":
            heading_color = QColor("#569cd6")
            code_color = QColor("#ce9178")
            link_color = QColor("#4ec9b0")
            active_bg = QColor("#3a3d41")
        else:
            heading_color = QColor("#0066cc")
            code_color = QColor("#cc0000")
            link_color = QColor("#0066cc")
            active_bg = QColor("#fffacd")

        for level in self.heading_fmts:
            self.heading_fmts[level].setForeground(heading_color)

        self.code_fmt.setForeground(code_color)
        self.link_fmt.setForeground(link_color)
        self.active_fmt.setBackground(active_bg)

    def highlightBlock(self, text: str) -> None:
        is_active = (
            self.currentBlock().blockNumber()
            == self.editor.textCursor().block().blockNumber()
        )
        n = len(text)
        formats: list = [None] * n

        for pattern, fmt_name in self.rules:
            for match in pattern.finditer(text):
                if fmt_name == "heading":
                    level = 0
                    for ch in text:
                        if ch == "#":
                            level += 1
                        else:
                            break
                    level = max(1, min(6, level))
                    fmt = self.heading_fmts.get(level, self.heading_fmts[6])
                    start, end = match.start(), match.end()
                elif fmt_name == "bold_italic":
                    fmt = self.bold_italic_fmt
                    start, end = match.start() + 3, match.end() - 3
                elif fmt_name == "bold":
                    fmt = self.bold_fmt
                    start, end = match.start() + 2, match.end() - 2
                elif fmt_name in ("italic", "code"):
                    fmt = getattr(self, f"{fmt_name}_fmt")
                    start, end = match.start() + 1, match.end() - 1
                else:
                    fmt = getattr(self, f"{fmt_name}_fmt")
                    start, end = match.start(), match.end()

                for i in range(max(0, start), min(n, end)):
                    formats[i] = fmt

        if is_active:
            for i in range(n):
                if formats[i] is None:
                    formats[i] = self.active_fmt
                else:
                    combined = QTextCharFormat(formats[i])
                    combined.setBackground(self.active_fmt.background())
                    formats[i] = combined

        i = 0
        while i < n:
            if formats[i] is not None:
                j = i
                while j < n and formats[j] is not None and formats[j] == formats[i]:
                    j += 1
                self.setFormat(i, j - i, formats[i])
                i = j
            else:
                i += 1

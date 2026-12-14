"""Объединённый редактор Markdown для обеих программ."""

from __future__ import annotations

import re

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
)
from PySide6.QtWidgets import QPlainTextEdit, QTextEdit

from .highlighter import MarkdownHighlighter
from .number_bar import NumberBar


class CodeEditor(QPlainTextEdit):
    """Редактор с номерами строк и подсветкой Markdown.

    В однопанельном режиме ``editor_idx`` не используется; в параллельном
    редакторе он указывает сторону (0 — оригинал, 1 — перевод).
    """

    paragraph_clicked = Signal(int, int, bool)  # editor_idx, pos, do_scroll

    def __init__(self, editor_idx: int = 0):
        super().__init__()
        self.editor_idx = editor_idx
        self._syncing = False
        self._mouse_click = False
        self._keyboard_nav = False
        self._is_typing = False

        # Цвета подсветки поиска (зависят от темы)
        self._search_all_color = QColor("#fff59d")
        self._search_current_bg = QColor("#ff9800")
        self._search_current_fg = QColor("#000000")

        self.number_bar = NumberBar(self)
        self.highlighter = MarkdownHighlighter(self)

        font = QFont("Consolas", 11)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)

        self.cursorPositionChanged.connect(self._on_cursor_changed)
        self.blockCountChanged.connect(self._update_number_bar_width)
        self.updateRequest.connect(self._update_number_bar)
        self._update_number_bar_width()

    # --- Тема и шрифт -------------------------------------------------

    def set_theme(self, theme: str) -> None:
        self.number_bar.set_theme(theme)
        self.highlighter.set_theme(theme)

        if theme == "dark":
            self._search_all_color = QColor("#554b00")
            self._search_current_bg = QColor("#d97706")
            self._search_current_fg = QColor("#ffffff")
        else:
            self._search_all_color = QColor("#fff59d")
            self._search_current_bg = QColor("#ff9800")
            self._search_current_fg = QColor("#000000")

    def set_font_size(self, size: int) -> None:
        font = self.font()
        font.setPointSize(size)
        self.setFont(font)
        self._update_number_bar_width()
        self.highlighter.set_base_font_size(size)

    # --- Позиция курсора ----------------------------------------------

    def capture_cursor_state(self) -> dict:
        """Запомнить курсор: позицию, блок, столбец и высоту на экране."""
        cursor = self.textCursor()
        block = cursor.block()
        return {
            "pos": cursor.position(),
            "block": block.blockNumber(),
            "block_text": block.text(),
            "column": cursor.columnNumber(),
            "y": self.cursorRect(cursor).top(),
        }

    def restore_cursor_state(self, state: dict) -> None:
        """Восстановить курсор по тексту блока и вернуть строку на ту же высоту."""
        if not state:
            return

        text = str(state.get("block_text", ""))
        block_num = int(state.get("block", 0) or 0)
        column = int(state.get("column", 0) or 0)

        doc = self.document()
        target_block = doc.findBlockByNumber(block_num)
        if target_block.text() != text and text:
            target_block = (
                self._find_block_by_text(text, block_num)
                or self._find_block_by_text(text.strip(), block_num, strip=True)
                or target_block
            )

        if target_block.isValid():
            column = max(0, min(column, target_block.length() - 1))
            cursor = QTextCursor(target_block)
            cursor.setPosition(target_block.position() + column)
        else:
            cursor = self.textCursor()
            pos = int(state.get("pos", 0) or 0)
            cursor.setPosition(max(0, min(pos, len(self.toPlainText()))))

        self.setTextCursor(cursor)

        if "y" in state:
            self.scroll_cursor_to_y(cursor, int(state.get("y", 0) or 0))

        # После замены текста подсветка активной строки могла сброситься.
        self.highlighter.refresh_active_block()

    def _find_block_by_text(self, text: str, near_block: int, strip: bool = False):
        """Найти блок с указанным текстом, ближайший к near_block."""
        best = None
        best_dist = None
        block = self.document().begin()
        number = 0
        while block.isValid():
            block_text = block.text().strip() if strip else block.text()
            if block_text == text:
                dist = abs(number - near_block)
                if best_dist is None or dist < best_dist:
                    best = block
                    best_dist = dist
            block = block.next()
            number += 1
        return best

    def scroll_cursor_to_y(self, cursor, target_y: int) -> None:
        """Прокрутить так, чтобы строка курсора была на target_y от верха viewport."""
        line_height = self.cursorRect(cursor).height() or self.fontMetrics().height()
        if line_height <= 0:
            return
        max_y = self.viewport().height() - line_height
        if max_y > 0:
            target_y = max(0, min(target_y, max_y))
        delta = self.cursorRect(cursor).top() - target_y
        if abs(delta) < 2:
            return
        scrollbar = self.verticalScrollBar()
        units = int(round(delta / line_height))
        if units == 0:
            units = 1 if delta > 0 else -1
        new_value = max(
            scrollbar.minimum(), min(scrollbar.value() + units, scrollbar.maximum())
        )
        scrollbar.setValue(new_value)

    # --- Мышь и геометрия ---------------------------------------------

    def mousePressEvent(self, event):
        self._mouse_click = True
        super().mousePressEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        cr = self.contentsRect()
        self.number_bar.setGeometry(
            QRect(cr.left(), cr.top(), self.number_bar.width(), cr.height())
        )

    def _update_number_bar_width(self, _=None):
        digits = len(str(max(1, self.blockCount())))
        width = self.fontMetrics().horizontalAdvance("9") * (digits + 1) + 10
        self.number_bar.setFixedWidth(width)
        self.setViewportMargins(width, 0, 0, 0)
        cr = self.contentsRect()
        self.number_bar.setGeometry(QRect(cr.left(), cr.top(), width, cr.height()))

    def _update_number_bar(self, rect, dy):
        if dy:
            self.number_bar.scroll(0, dy)
        else:
            self.number_bar.update(0, rect.y(), self.number_bar.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_number_bar_width()

    def _on_cursor_changed(self):
        if self._syncing:
            return
        pos = self.textCursor().position()
        do_scroll = (self._mouse_click or self._keyboard_nav) and not self._is_typing
        self._mouse_click = False
        self._keyboard_nav = False
        self._is_typing = False
        self.paragraph_clicked.emit(self.editor_idx, pos, do_scroll)

    # --- Клавиатура и форматирование ----------------------------------

    def keyPressEvent(self, event):
        mods = event.modifiers()
        key = event.key()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)

        nav_keys = {
            Qt.Key.Key_Up,
            Qt.Key.Key_Down,
            Qt.Key.Key_Left,
            Qt.Key.Key_Right,
            Qt.Key.Key_PageUp,
            Qt.Key.Key_PageDown,
            Qt.Key.Key_Home,
            Qt.Key.Key_End,
        }

        if key in nav_keys:
            self._keyboard_nav = True
            self._is_typing = False
        elif ctrl:
            self._is_typing = False
            self._keyboard_nav = False
        elif key in (
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
            Qt.Key.Key_Backspace,
            Qt.Key.Key_Delete,
        ):
            self._is_typing = False
            self._keyboard_nav = False
        elif len(event.text()) > 0 and not event.text().isspace():
            self._is_typing = True
            self._keyboard_nav = False
        else:
            self._is_typing = False
            self._keyboard_nav = False

        if ctrl and not shift and key == Qt.Key.Key_B:
            self.format_line("bold")
            return
        if ctrl and not shift and key == Qt.Key.Key_I:
            self.format_line("italic")
            return
        if ctrl and shift and key == Qt.Key.Key_B:
            self.format_line("bold_italic")
            return
        if ctrl and key in (
            Qt.Key.Key_1,
            Qt.Key.Key_2,
            Qt.Key.Key_3,
            Qt.Key.Key_4,
            Qt.Key.Key_5,
        ):
            level = {
                Qt.Key.Key_1: 1,
                Qt.Key.Key_2: 2,
                Qt.Key.Key_3: 3,
                Qt.Key.Key_4: 4,
                Qt.Key.Key_5: 5,
            }[key]
            self.format_line(f"h{level}")
            return

        super().keyPressEvent(event)

    def format_line(self, kind: str) -> None:
        """Форматирует текущий блок (строку/абзац Qt)."""
        cursor = self.textCursor()
        block = cursor.block()
        if not block.isValid():
            return

        text = block.text()
        start = block.position()

        if kind.startswith("h") and kind[1:].isdigit():
            level = int(kind[1])
            level = max(1, min(6, level))
            body = re.sub(r"^#{1,6}\s*", "", text)
            new_text = (
                f"{'#' * level} {body.lstrip()}" if body.strip() else f"{'#' * level} "
            )
            cursor.beginEditBlock()
            cursor.setPosition(start)
            cursor.movePosition(
                QTextCursor.MoveOperation.EndOfBlock,
                QTextCursor.MoveMode.KeepAnchor,
            )
            cursor.insertText(new_text)
            cursor.endEditBlock()
            return

        markers = {
            "bold_italic": "***",
            "bold": "**",
            "italic": "*",
        }
        if kind not in markers:
            return
        m = markers[kind]

        core = text
        core = re.sub(r"^(\*{1,3})", "", core)
        core = re.sub(r"(\*{1,3})$", "", core)
        stripped = text.strip()
        if (
            stripped.startswith(m)
            and stripped.endswith(m)
            and len(stripped) >= 2 * len(m)
        ):
            new_text = core
        else:
            new_text = f"{m}{core}{m}"

        cursor.beginEditBlock()
        cursor.setPosition(start)
        cursor.movePosition(
            QTextCursor.MoveOperation.EndOfBlock,
            QTextCursor.MoveMode.KeepAnchor,
        )
        cursor.insertText(new_text)
        cursor.endEditBlock()

    # --- Подсветка -----------------------------------------------------

    def highlight_line_at(self, pos: int, color: QColor) -> None:
        """Подсветка одной строки на всю ширину без текстового selection."""
        block = self.document().findBlock(pos)
        if not block.isValid():
            self.setExtraSelections([])
            return
        sel = QTextEdit.ExtraSelection()
        sel.format.setBackground(color)
        sel.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        c = QTextCursor(block)
        c.clearSelection()
        sel.cursor = c
        self.setExtraSelections([sel])
        self.viewport().update()

    def clear_line_highlight(self) -> None:
        self.setExtraSelections([])
        self.viewport().update()

    def highlight_search_matches(self, ranges, current=None, select_all=False):
        """Подсветить вхождения поиска."""
        if not select_all:
            self.setExtraSelections([])
            return

        all_fmt = QTextCharFormat()
        all_fmt.setBackground(self._search_all_color)

        cur_fmt = QTextCharFormat()
        cur_fmt.setBackground(self._search_current_bg)
        cur_fmt.setForeground(self._search_current_fg)

        cur_span = (current[0], current[1]) if current is not None else None

        extras = []
        for start, end in ranges:
            if start >= end:
                continue
            sel = QTextEdit.ExtraSelection()
            sel.format = cur_fmt if cur_span == (start, end) else all_fmt
            cursor = self.textCursor()
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            sel.cursor = cursor
            extras.append(sel)

        self.setExtraSelections(extras)

    def clear_search_highlight(self) -> None:
        self.setExtraSelections([])

    # --- Абзацы (для параллельной синхронизации) ----------------------

    def get_line_info(self, pos: int) -> dict | None:
        """Каждая строка (блок) = отдельный абзац. Пустая строка тоже абзац."""
        block = self.document().findBlock(pos)
        if not block.isValid():
            return None

        line_no = block.blockNumber()
        is_empty = not block.text().strip()

        return {
            "line_no": line_no,
            "is_empty": is_empty,
            "para_idx": line_no,
            "offset": 0,
            "para_start_line": line_no,
            "para_end_line": line_no + 1,
            "position": block.position(),
        }

    def get_paragraph_range(self, para_idx: int) -> tuple[int, int] | None:
        """(start_line, end_line exclusive) — ровно одна строка."""
        if para_idx < 0 or para_idx >= self.blockCount():
            return None
        return (para_idx, para_idx + 1)

    def get_paragraph_position(self, idx: int):
        """Позиция начала абзаца idx."""
        r = self.get_paragraph_range(idx)
        if r is None:
            return None
        block = self.document().findBlockByNumber(r[0])
        return block.position() if block.isValid() else None

    def get_paragraph_index(self, pos: int) -> int:
        block = self.document().findBlock(pos)
        if not block.isValid():
            return -1
        return block.blockNumber()

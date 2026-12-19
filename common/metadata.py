"""Метаданные книги (.bnf): схема, история тегов и диалог редактирования."""

from __future__ import annotations

import json
import re
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QStyle,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

DEFAULT_BNF = {
    "title": "",
    "orig_name": "",
    "author": "",
    "lang": "ru",
    "tags": [],
    "favorite": False,
    "description": "",
}

TAG_HISTORY_PATH = Path.home() / ".bnf_tag_history.json"


def _load_tag_history() -> list[str]:
    """Загрузить историю тегов из ~/.bnf_tag_history.json."""
    try:
        if TAG_HISTORY_PATH.exists():
            data = json.loads(TAG_HISTORY_PATH.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [str(t).strip() for t in data if str(t).strip()]
    except Exception:
        pass
    return []


def _save_tag_history(tags: list[str]) -> None:
    """Сохранить уникальные теги в историю (сортировка по алфавиту)."""
    existing = set(_load_tag_history())
    for t in tags:
        t = str(t).strip()
        if t:
            existing.add(t)
    try:
        TAG_HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
        sorted_tags = sorted(existing, key=lambda s: s.casefold())
        TAG_HISTORY_PATH.write_text(
            json.dumps(sorted_tags, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    except Exception:
        pass


def _parse_filename_title_author(base_name: str) -> tuple[str, str]:
    """Из имени файла вида «Название [Автор]» извлечь title и author."""
    name = base_name.strip()
    for suf in (".en.md", ".ru.md", ".md", ".bnf"):
        if name.lower().endswith(suf):
            name = name[: -len(suf)]
    m = re.match(r"^(.+?)\s*\[([^\]]+)\]\s*$", name)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return name, ""


class FlowLayout(QLayout):
    """Layout, который размещает виджеты в несколько строк с переносом."""

    def __init__(self, parent=None, margin=0, spacing=-1):
        super().__init__(parent)
        self._items = []
        self._spacing = spacing
        if margin >= 0:
            self.setContentsMargins(margin, margin, margin, margin)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        size += QSize(m.left() + m.right(), m.top() + m.bottom())
        return size

    def spacing(self):
        if self._spacing >= 0:
            return self._spacing
        parent = self.parentWidget()
        if parent is not None:
            return parent.style().pixelMetric(
                QStyle.PixelMetric.PM_LayoutHorizontalSpacing
            )
        return 6

    def _do_layout(self, rect, test_only):
        m = self.contentsMargins()
        effective_rect = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x = effective_rect.x()
        y = effective_rect.y()
        line_height = 0
        spacing = self.spacing()

        for item in self._items:
            item_size = item.sizeHint()

            next_x = x + item_size.width() + spacing
            if next_x - spacing > effective_rect.right() and line_height > 0:
                x = effective_rect.x()
                y = y + line_height + spacing
                next_x = x + item_size.width() + spacing
                line_height = 0

            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), item_size))

            x = next_x
            line_height = max(line_height, item_size.height())

        return y + line_height - rect.y() + m.bottom()


class TagChip(QWidget):
    """Виджет-тег в виде «пилюли». Кликабельный, меняет цвет."""

    clicked = Signal(str, bool)  # tag_name, is_selected

    def __init__(self, text: str, selected: bool = False, parent=None):
        super().__init__(parent)
        self.text = text
        self.selected = selected
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self._hover = False
        self._theme = "light"
        self._update_style()

    def set_theme(self, theme: str) -> None:
        """Применить тему к цветам тега."""
        self._theme = theme
        self._update_style()

    def _update_style(self):
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        if self.selected:
            bg = QColor("#1557b0") if self._hover else QColor("#1a73e8")
            fg = QColor("white")
        elif self._theme == "dark":
            bg = QColor("#4a4a4a") if self._hover else QColor("#3c3c3c")
            fg = QColor("#dddddd")
        else:
            bg = QColor("#d0d0d0") if self._hover else QColor("#e0e0e0")
            fg = QColor("#333")

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(self.rect(), 12, 12)

        painter.setPen(fg)
        font = QFont("Segoe UI", 10)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.selected = not self.selected
            self._update_style()
            self.clicked.emit(self.text, self.selected)
        super().mousePressEvent(event)

    def enterEvent(self, event):
        self._hover = True
        self._update_style()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self._update_style()
        super().leaveEvent(event)

    def sizeHint(self):
        font_metrics = self.fontMetrics()
        text_width = font_metrics.horizontalAdvance(self.text)
        return QSize(text_width + 24, 28)


class MetadataDialog(QDialog):
    """Редактор метаданных книги (.bnf).

    schema:
      title, orig_name, author, lang, tags (list), favorite (bool), description
    """

    def __init__(
        self,
        parent,
        data: dict | None = None,
        path: str = "",
        file_base_name: str = "",
        default_lang: str = "ru",
        show_orig_name: bool = False,
        theme: str = "light",
    ):
        super().__init__(parent)
        self._default_lang = default_lang
        self._theme = theme
        self.setWindowTitle("Метаданные книги (.bnf)")
        self.setMinimumWidth(1100)
        self.setMinimumHeight(820 if show_orig_name else 800)

        data = {**DEFAULT_BNF, **(data or {})}
        tags_raw = data.get("tags") or []
        if isinstance(tags_raw, str):
            current_tags = [t.strip() for t in tags_raw.split(",") if t.strip()]
        elif isinstance(tags_raw, list):
            current_tags = [str(t).strip() for t in tags_raw if str(t).strip()]
        else:
            current_tags = []

        title = str(data.get("title") or "").strip()
        author = str(data.get("author") or "").strip()
        if file_base_name and (not title or not author):
            parsed_title, parsed_author = _parse_filename_title_author(file_base_name)
            if not title and parsed_title:
                title = parsed_title
            if not author and parsed_author:
                author = parsed_author

        layout = QVBoxLayout(self)
        if path:
            layout.addWidget(QLabel(f"Файл: {path}"))

        form = QFormLayout()

        self.title_edit = QLineEdit(title)
        form.addRow("Название:", self.title_edit)

        self.orig_name_edit = QLineEdit(str(data.get("orig_name") or ""))
        if show_orig_name:
            form.addRow("Оригинальное название:", self.orig_name_edit)

        self.author_edit = QLineEdit(author)
        form.addRow("Автор:", self.author_edit)

        self.lang_edit = QLineEdit(default_lang)
        self.lang_edit.setReadOnly(True)
        self.lang_edit.setToolTip(f"Пока фиксированное значение {default_lang}")
        form.addRow("Язык:", self.lang_edit)

        self.favorite_cb = QCheckBox()
        fav = data.get("favorite")
        if isinstance(fav, str):
            fav = fav.lower() in ("1", "true", "yes", "да")
        self.favorite_cb.setChecked(bool(fav))
        form.addRow("Избранное", self.favorite_cb)

        tags_box = QGroupBox("Теги")
        tags_layout = QVBoxLayout(tags_box)

        self.tags_container = QWidget()
        self.tags_flow = FlowLayout(self.tags_container, margin=4, spacing=4)
        self.tags_container.setLayout(self.tags_flow)
        self.tags_container.setMinimumHeight(80)
        self.tags_container.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        tags_layout.addWidget(self.tags_container)

        self._tag_chips: dict[str, TagChip] = {}

        history = _load_tag_history()
        all_known = sorted(
            set(history) | set(current_tags),
            key=lambda s: s.casefold(),
        )

        for tag in all_known:
            self._add_tag_chip(tag, tag in current_tags)

        add_row = QHBoxLayout()
        self.new_tag_edit = QLineEdit()
        self.new_tag_edit.setPlaceholderText("Новый тег…")
        self.new_tag_edit.returnPressed.connect(self._add_new_tag)
        btn_add_tag = QPushButton("Добавить")
        btn_add_tag.clicked.connect(self._add_new_tag)
        add_row.addWidget(self.new_tag_edit, 1)
        add_row.addWidget(btn_add_tag)
        tags_layout.addLayout(add_row)

        form.addRow(tags_box)

        self.description_edit = QTextEdit()
        self.description_edit.setPlainText(str(data.get("description") or ""))
        self.description_edit.setMaximumHeight(120)
        form.addRow("Описание:", self.description_edit)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.set_theme(theme)

    def set_theme(self, theme: str) -> None:
        """Применить тему к цветам диалога и его виджетам."""
        self._theme = theme
        if theme == "dark":
            self.lang_edit.setStyleSheet("background: #2d2d30; color: #aaaaaa;")
        else:
            self.lang_edit.setStyleSheet("background: #f0f0f0; color: #555;")
        for chip in self._tag_chips.values():
            chip.set_theme(theme)

    def keyPressEvent(self, event):
        if (
            event.modifiers() == Qt.KeyboardModifier.ControlModifier
            and event.key() == Qt.Key.Key_S
        ):
            self.accept()
            return
        super().keyPressEvent(event)

    def _add_tag_chip(self, tag: str, selected: bool) -> None:
        if tag in self._tag_chips:
            chip = self._tag_chips[tag]
            if chip.selected != selected:
                chip.selected = selected
                chip._update_style()
            return

        chip = TagChip(tag, selected)
        chip.set_theme(self._theme)
        chip.clicked.connect(self._on_tag_clicked)
        self._tag_chips[tag] = chip
        self.tags_flow.addWidget(chip)

    def _on_tag_clicked(self, tag: str, selected: bool) -> None:
        pass  # состояние уже обновлено в TagChip

    def _add_new_tag(self) -> None:
        text = self.new_tag_edit.text().strip()
        if not text:
            return
        self._add_tag_chip(text, True)
        self.new_tag_edit.clear()

    def result_data(self) -> dict:
        selected_tags = [tag for tag, chip in self._tag_chips.items() if chip.selected]
        all_tags = list(self._tag_chips.keys())
        _save_tag_history(all_tags)

        return {
            "title": self.title_edit.text().strip(),
            "orig_name": self.orig_name_edit.text().strip(),
            "author": self.author_edit.text().strip(),
            "lang": self._default_lang,
            "tags": selected_tags,
            "favorite": self.favorite_cb.isChecked(),
            "description": self.description_edit.toPlainText().strip(),
        }

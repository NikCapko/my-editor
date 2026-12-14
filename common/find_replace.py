"""Диалог поиска и замены, общий для однопанельного и параллельного режимов."""

from __future__ import annotations

import re
from typing import Any

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QVBoxLayout,
)


class FindReplaceDialog(QDialog):
    """Поиск и замена: regex, учёт регистра.

    ``editors_provider`` — функция без аргументов, возвращающая список
    редакторов (``CodeEditor``). В однопанельном режиме передаётся один
    редактор, в параллельном — два; тогда показывается выбор панели.
    """

    HISTORY_LIMIT = 20
    _HISTORY_KEY_FIND = "find_replace/history_find"
    _HISTORY_KEY_REPL = "find_replace/history_replace"

    def __init__(self, parent, editors_provider, multi: bool = False):
        super().__init__(parent)
        self.main = parent
        self._editors_provider = editors_provider
        self._multi = multi
        self._last_editor: Any = None
        self._active_editor: Any = None  # панель, с которой открыли диалог
        self._replace_mode = True
        self.setMinimumWidth(480)

        layout = QVBoxLayout(self)

        form = QFormLayout()
        self.find_edit = self._setup_combo("Что искать…")
        self._combo_line_edit(self.find_edit).returnPressed.connect(self.find_next)
        form.addRow("Найти:", self.find_edit)

        self.replace_label = QLabel("Заменить на:")
        self.replace_edit = self._setup_combo("На что заменить…")
        self._combo_line_edit(self.replace_edit).returnPressed.connect(
            self.replace_one
        )
        form.addRow(self.replace_label, self.replace_edit)
        layout.addLayout(form)

        opts = QHBoxLayout()
        self.case_cb = QCheckBox("Учитывать регистр")
        self.case_cb.setToolTip("Если включено — Hello и hello считаются разными")
        self.regex_cb = QCheckBox("Регулярное выражение")
        self.regex_cb.setToolTip(
            "Синтаксис Python re; в замене доступны \\1, \\g<name>"
        )
        self.select_all_cb = QCheckBox("Выделить все")
        self.select_all_cb.setToolTip("Подсвечивать все найденные совпадения")
        self.select_all_cb.toggled.connect(self._on_select_all_toggled)
        opts.addWidget(self.case_cb)
        opts.addWidget(self.regex_cb)
        opts.addWidget(self.select_all_cb)
        opts.addStretch()
        layout.addLayout(opts)

        if self._multi:
            side_row = QHBoxLayout()
            side_row.addWidget(QLabel("Где:"))
            self.scope = QComboBox()
            self.scope.addItem("Активная панель", "focus")
            self.scope.addItem("Оригинал (слева)", "en")
            self.scope.addItem("Перевод (справа)", "ru")
            self.scope.addItem("Обе панели", "both")
            side_row.addWidget(self.scope, 1)
            layout.addLayout(side_row)

        btns = QHBoxLayout()
        self.btn_prev = QPushButton("Найти ранее")
        self.btn_prev.clicked.connect(self.find_prev)
        self.btn_next = QPushButton("Найти далее")
        self.btn_next.setDefault(True)
        self.btn_next.clicked.connect(self.find_next)
        self.btn_repl = QPushButton("Заменить")
        self.btn_repl.clicked.connect(self.replace_one)
        self.btn_all = QPushButton("Заменить все")
        self.btn_all.clicked.connect(self.replace_all)
        btns.addWidget(self.btn_prev)
        btns.addWidget(self.btn_next)
        btns.addWidget(self.btn_repl)
        btns.addWidget(self.btn_all)
        layout.addLayout(btns)

        self.status = QLabel("")
        self.status.setStyleSheet("color: #555;")
        layout.addWidget(self.status)

        close_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_box.rejected.connect(self.reject)
        layout.addWidget(close_box)

        self.find_edit.setFocus()
        self._load_history()

    # --- Редакторы ----------------------------------------------------

    def _all_editors(self):
        return list(self._editors_provider() or [])

    def _editors(self):
        editors = self._all_editors()
        if not self._multi:
            return editors
        mode = self.scope.currentData() if hasattr(self, "scope") else "focus"
        if mode == "en":
            return editors[:1]
        if mode == "ru":
            return editors[1:2]
        if mode == "both":
            return editors
        if self._active_editor in editors:
            return [self._active_editor]
        return editors[:1]

    def _current_cursor_span(self):
        """(editor, (start, end)) активного редактора, если есть выделение."""
        for editor in self._all_editors():
            cur = editor.textCursor()
            if cur.hasSelection():
                return editor, (cur.selectionStart(), cur.selectionEnd())
        return None, None

    # --- История ------------------------------------------------------

    @staticmethod
    def _combo_line_edit(combo: QComboBox) -> QLineEdit:
        le = combo.lineEdit()
        assert le is not None
        return le

    def _setup_combo(self, placeholder: str) -> QComboBox:
        cb = QComboBox()
        cb.setEditable(True)
        cb.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        cb.setMaxVisibleItems(12)
        self._combo_line_edit(cb).setPlaceholderText(placeholder)
        cb.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        cb.setMinimumContentsLength(24)
        cb.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        cb.customContextMenuRequested.connect(
            lambda pos, c=cb: self._history_context_menu(c, pos)
        )
        return cb

    def _history_context_menu(self, combo: QComboBox, pos) -> None:
        menu = QMenu(self)
        act_clear = menu.addAction("Очистить историю")
        act_clear.setEnabled(combo.count() > 0)
        chosen = menu.exec(combo.mapToGlobal(pos))
        if chosen is act_clear:
            combo.clear()
            self._save_history()

    def _combo_text(self, combo: QComboBox) -> str:
        return combo.currentText()

    def _remember(self, combo: QComboBox, value: str) -> None:
        if not value:
            return
        for i in range(combo.count() - 1, -1, -1):
            if combo.itemText(i) == value:
                combo.removeItem(i)
        combo.insertItem(0, value)
        while combo.count() > self.HISTORY_LIMIT:
            combo.removeItem(combo.count() - 1)
        combo.setCurrentIndex(0)
        self._save_history()

    def _load_history(self) -> None:
        s = QSettings()
        for combo, key in (
            (self.find_edit, self._HISTORY_KEY_FIND),
            (self.replace_edit, self._HISTORY_KEY_REPL),
        ):
            items = s.value(key, [])
            if not isinstance(items, list):
                items = []
            combo.blockSignals(True)
            combo.clear()
            for it in items[: self.HISTORY_LIMIT]:
                combo.addItem(str(it))
            combo.setCurrentIndex(-1)
            combo.setEditText("")
            combo.blockSignals(False)

    def _save_history(self) -> None:
        s = QSettings()
        s.setValue(
            self._HISTORY_KEY_FIND,
            [self.find_edit.itemText(i) for i in range(self.find_edit.count())],
        )
        s.setValue(
            self._HISTORY_KEY_REPL,
            [self.replace_edit.itemText(i) for i in range(self.replace_edit.count())],
        )

    def set_replace_mode(self, enabled: bool) -> None:
        self._replace_mode = enabled
        self.setWindowTitle("Заменить" if enabled else "Найти")
        self.replace_label.setVisible(enabled)
        self.replace_edit.setVisible(enabled)
        self.btn_repl.setVisible(enabled)
        self.btn_all.setVisible(enabled)
        self.adjustSize()

    # --- Поиск --------------------------------------------------------

    def _pattern(self):
        raw = self._combo_text(self.find_edit)
        if not raw:
            self.status.setText("Введите строку поиска")
            self.status.setStyleSheet("color: #c5221f;")
            return None

        flags = 0
        if not self.case_cb.isChecked():
            flags |= re.IGNORECASE

        try:
            if self.regex_cb.isChecked():
                return re.compile(raw, flags)
            return re.compile(re.escape(raw), flags)
        except re.error as e:
            self.status.setText(f"Ошибка regex: {e}")
            self.status.setStyleSheet("color: #c5221f;")
            return None

    def _select_match(self, editor, start: int, end: int) -> None:
        cursor = editor.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        editor.setTextCursor(cursor)
        editor.centerCursor()
        editor.setFocus()
        editor.paragraph_clicked.emit(editor.editor_idx, start, True)

    def _highlight_all_in_editors(self, pat, current_editor=None, current_span=None):
        if pat is None:
            return
        select_all = self.select_all_cb.isChecked()
        for editor in self._editors():
            text = editor.toPlainText()
            ranges = [(m.start(), m.end()) for m in pat.finditer(text)]
            cur = current_span if editor is current_editor else None
            editor.highlight_search_matches(ranges, current=cur, select_all=select_all)

    def _clear_all_search_highlights(self) -> None:
        for editor in self._all_editors():
            editor.clear_search_highlight()

    def _on_select_all_toggled(self, checked: bool) -> None:
        pat = self._pattern()
        if pat is None:
            self._clear_all_search_highlights()
            return
        cur_editor, cur_span = self._current_cursor_span()
        self._highlight_all_in_editors(
            pat, current_editor=cur_editor, current_span=cur_span
        )

    def reject(self) -> None:
        self._clear_all_search_highlights()
        super().reject()

    def closeEvent(self, event) -> None:
        self._clear_all_search_highlights()
        super().closeEvent(event)

    def find_next(self) -> None:
        self._find(forward=True)

    def find_prev(self) -> None:
        self._find(forward=False)

    def _find(self, forward: bool = True) -> None:
        pat = self._pattern()
        if pat is None:
            return

        editors = self._editors()
        for editor in editors:
            text = editor.toPlainText()
            cursor = editor.textCursor()
            if forward:
                start_at = (
                    cursor.selectionEnd()
                    if cursor.hasSelection()
                    else cursor.position()
                )
                if self._last_editor is not editor and len(editors) > 1:
                    start_at = 0
                m = pat.search(text, start_at)
                if m is None and start_at > 0:
                    m = pat.search(text, 0)
            else:
                start_at = (
                    cursor.selectionStart()
                    if cursor.hasSelection()
                    else cursor.position()
                )
                matches = list(pat.finditer(text))
                m = None
                for cand in reversed(matches):
                    if cand.start() < start_at:
                        m = cand
                        break
                if m is None and matches:
                    m = matches[-1]

            if m is not None:
                self._remember(self.find_edit, self._combo_text(self.find_edit))
                self._select_match(editor, m.start(), m.end())
                self._last_editor = editor
                self._highlight_all_in_editors(
                    pat, current_editor=editor, current_span=(m.start(), m.end())
                )
                total = sum(
                    len(list(pat.finditer(ed.toPlainText()))) for ed in self._editors()
                )
                case_info = (
                    "с учётом регистра"
                    if self.case_cb.isChecked()
                    else "без учёта регистра"
                )
                self.status.setText(
                    f"Найдено «{m.group()}» — совпадение, всего: {total} ({case_info})"
                )
                self.status.setStyleSheet("color: #188038;")
                return

        self._highlight_all_in_editors(pat)
        self.status.setText("Ничего не найдено")
        self.status.setStyleSheet("color: #c5221f;")

    # --- Замена -------------------------------------------------------

    def replace_one(self) -> None:
        if not self._replace_mode:
            self.find_next()
            return
        pat = self._pattern()
        if pat is None:
            return
        repl = self.replace_edit.currentText()
        for editor in self._editors():
            cursor = editor.textCursor()
            if not cursor.hasSelection():
                continue
            selected = cursor.selectedText().replace(chr(0x2029), chr(10))
            m = pat.fullmatch(selected)
            if m is None:
                continue
            try:
                if self.regex_cb.isChecked():
                    new = pat.sub(repl, selected, count=1)
                else:
                    new = repl
            except re.error as e:
                self.status.setText(f"Ошибка замены: {e}")
                self.status.setStyleSheet("color: #c5221f;")
                return
            cursor.insertText(new)
            self._remember(self.find_edit, self._combo_text(self.find_edit))
            self.status.setText("Заменено 1")
            self.status.setStyleSheet("color: #188038;")
            self.find_next()
            return
        self.find_next()

    def replace_all(self) -> None:
        if not self._replace_mode:
            return
        pat = self._pattern()
        if pat is None:
            return
        repl = self.replace_edit.currentText()
        total = 0

        for editor in self._editors():
            text = editor.toPlainText()
            matches = list(pat.finditer(text))
            if not matches:
                continue

            try:
                if self.regex_cb.isChecked():
                    pat.sub(repl, matches[0].group(), count=1)
            except re.error as e:
                self.status.setText(f"Ошибка замены: {e}")
                self.status.setStyleSheet("color: #c5221f;")
                return

            cursor_state = editor.capture_cursor_state()
            cursor = editor.textCursor()
            cursor.beginEditBlock()
            for m in reversed(matches):
                cursor.setPosition(m.start())
                cursor.setPosition(m.end(), QTextCursor.MoveMode.KeepAnchor)
                try:
                    new_text = (
                        pat.sub(repl, m.group(), count=1)
                        if self.regex_cb.isChecked()
                        else repl
                    )
                    cursor.insertText(new_text)
                except re.error:
                    continue
            cursor.endEditBlock()

            editor.restore_cursor_state(cursor_state)
            total += len(matches)

        if total:
            self._remember(self.find_edit, self._combo_text(self.find_edit))
            self.status.setText(f"Заменено: {total} (Ctrl+Z для отмены)")
            self.status.setStyleSheet("color: #188038;")
            pat2 = self._pattern()
            if pat2 is not None:
                self._highlight_all_in_editors(pat2)
        else:
            self.status.setText("Нечего заменять")
            self.status.setStyleSheet("color: #c5221f;")

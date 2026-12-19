#!/usr/bin/env python3
"""Parallel Markdown Editor — параллельный перевод.

Оригинал (.en.md) слева, перевод (.ru.md) справа. Собран из общих модулей
пакета ``common``. Запуск::

    python parallel_editor.py [файл.en.md | файл.ru.md]
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import (
    QEvent,
    QFileSystemWatcher,
    QSettings,
    QTimer,
    QUrl,
)
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QDesktopServices,
    QKeySequence,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QRadioButton,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from common.app import FileOpenApplication
from common.bnf import load_bnf, save_bnf
from common.collapsible_widget import CollapsibleWidget
from common.editor import CodeEditor
from common.export import export_file
from common.file_positions import FilePositions
from common.find_replace import FindReplaceDialog
from common.metadata import MetadataDialog
from common.outline import HeadingOutline
from common.recent_files import RecentFiles
from common.settings_dialog import open_font_size_dialog
from common.text_corrector import normalize_text
from common.theme import apply_app_theme
from structure_checker import (
    ProblemType,
    StructureChecker,
    StructureCheckThread,
    StructureProblem,
)
from structure_panel import StructurePanel


class ParallelEditor(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Parallel Markdown Editor")
        self.resize(1400, 800)
        self._current_theme = "light"
        self._font_size = 11

        self._en_path = None
        self._ru_path = None
        self.current_file_base = None
        self._restoring_positions = False

        self._positions = FilePositions()
        self._recent = RecentFiles(
            on_open=self.open_path,
            on_forget_positions=self._forget_file_positions,
            on_clear_positions=self._positions.clear,
            parent=self,
        )

        # Debounce для сохранения позиций курсора/скролла
        self._positions_timer = QTimer()
        self._positions_timer.setSingleShot(True)
        self._positions_timer.setInterval(500)
        self._positions_timer.timeout.connect(self._save_current_positions)

        # Отслеживание изменений файлов на диске другими программами.
        self._disk_fingerprints: dict[str, str | None] = {"en": None, "ru": None}
        self._file_watcher = QFileSystemWatcher(self)
        self._file_watcher.fileChanged.connect(self._on_watched_path_changed)
        self._file_watcher.directoryChanged.connect(self._on_watched_path_changed)
        self._file_check_timer = QTimer(self)
        self._file_check_timer.setSingleShot(True)
        self._file_check_timer.setInterval(300)
        self._file_check_timer.timeout.connect(self._check_external_changes)

        # Debounce для оглавлений
        self._outline_timer_en = QTimer()
        self._outline_timer_en.setSingleShot(True)
        self._outline_timer_en.setInterval(500)
        self._outline_timer_en.timeout.connect(self._rebuild_left_outline)

        self._outline_timer_ru = QTimer()
        self._outline_timer_ru.setSingleShot(True)
        self._outline_timer_ru.setInterval(500)
        self._outline_timer_ru.timeout.connect(self._rebuild_right_outline)

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(2)

        headers = QHBoxLayout()
        self.lbl_en = QLabel("Оригинал (.en.md)")
        self.lbl_en.setStyleSheet("font-weight: bold; color: #1a73e8;")
        self.lbl_ru = QLabel("Перевод (.ru.md)")
        self.lbl_ru.setStyleSheet("font-weight: bold; color: #188038;")
        headers.addWidget(self.lbl_en, 1)
        headers.addWidget(self.lbl_ru, 1)
        root.addLayout(headers)

        editors_row = QHBoxLayout()
        editors_row.setSpacing(2)

        self.left_outline = HeadingOutline("left")
        self.left_collapsible = CollapsibleWidget(
            "Оглавление",
            settings_key="left_outline",
            orientation="vertical",
        )
        self.left_collapsible.add_widget(self.left_outline)
        self.left_collapsible.setMinimumWidth(0)
        self.left_collapsible.setMaximumWidth(202)

        self.left_editor = CodeEditor(0)
        self.right_editor = CodeEditor(1)
        self.right_outline = HeadingOutline("right")
        self.right_collapsible = CollapsibleWidget(
            "Оглавление",
            settings_key="right_outline",
            orientation="vertical",
        )
        self.right_collapsible.add_widget(self.right_outline)
        self.right_collapsible.setMinimumWidth(0)
        self.right_collapsible.setMaximumWidth(202)

        editors_row.addWidget(self.left_collapsible, 0)
        editors_row.addWidget(self.left_editor, 1)
        editors_row.addWidget(self.right_editor, 1)
        editors_row.addWidget(self.right_collapsible, 0)
        root.addLayout(editors_row, 1)

        self.editors = [self.left_editor, self.right_editor]
        self.left_editor.paragraph_clicked.connect(self._sync_paragraph)
        self.right_editor.paragraph_clicked.connect(self._sync_paragraph)
        self.left_editor.document().contentsChange.connect(
            lambda *_args: self._on_text_changed("en")
        )
        self.right_editor.document().contentsChange.connect(
            lambda *_args: self._on_text_changed("ru")
        )
        self.left_editor.document().modificationChanged.connect(
            self._on_document_modified
        )
        self.right_editor.document().modificationChanged.connect(
            self._on_document_modified
        )
        self.left_editor.cursorPositionChanged.connect(
            lambda: self._update_active_heading(self.left_editor, self.left_outline)
        )
        self.right_editor.cursorPositionChanged.connect(
            lambda: self._update_active_heading(self.right_editor, self.right_outline)
        )
        self.left_outline.heading_activated.connect(
            lambda pos: self._goto_heading(self.left_editor, pos)
        )
        self.right_outline.heading_activated.connect(
            lambda pos: self._goto_heading(self.right_editor, pos)
        )

        self.setStatusBar(QStatusBar())
        self._create_menu()

        # --- Статистика в статус-баре ---
        self._stats_timer = QTimer()
        self._stats_timer.setSingleShot(True)
        self._stats_timer.setInterval(1000)
        self._stats_timer.timeout.connect(self._update_stats)

        self.stats_label = QLabel("")
        self.stats_label.setStyleSheet("padding: 0 8px;")
        self.statusBar().addPermanentWidget(self.stats_label)

        self.cursor_label = QLabel("")
        self.cursor_label.setStyleSheet("padding: 0 8px;")
        self.statusBar().addPermanentWidget(self.cursor_label)

        self.left_editor.document().contentsChange.connect(
            self._schedule_stats_update
        )
        self.right_editor.document().contentsChange.connect(
            self._schedule_stats_update
        )
        self.left_editor.cursorPositionChanged.connect(self._update_cursor_position)
        self.right_editor.cursorPositionChanged.connect(self._update_cursor_position)

        for editor in (self.left_editor, self.right_editor):
            editor.cursorPositionChanged.connect(self._schedule_positions_save)
            editor.verticalScrollBar().valueChanged.connect(
                self._schedule_positions_save
            )

        # Инициализация проверки структуры
        self.structure_checker = StructureChecker()
        self.structure_thread = StructureCheckThread(self.structure_checker)
        self.structure_thread.finished.connect(self._on_structure_check_finished)
        self.structure_thread.started.connect(self._on_structure_check_started)

        self._structure_check_timer = QTimer()
        self._structure_check_timer.setSingleShot(True)
        self._structure_check_timer.setInterval(1000)
        self._structure_check_timer.timeout.connect(self._run_structure_check)

        self.structure_collapsible = CollapsibleWidget(
            "Проверка структуры",
            settings_key="structure_check",
            orientation="horizontal",
            parent=self,
        )

        self.structure_panel = StructurePanel()
        self.structure_panel.setMaximumHeight(150)
        self.structure_panel.problem_activated.connect(self._on_structure_problem)
        self.structure_panel.filters_changed.connect(self._schedule_structure_check)

        self.structure_status = QLabel("✓ Структура проверена")
        self.structure_status.setStyleSheet("color: #188038; padding: 4px;")

        self.left_editor.document().contentsChange.connect(
            self._schedule_structure_check
        )
        self.right_editor.document().contentsChange.connect(
            self._schedule_structure_check
        )

        structure_box = QGroupBox("Проверка структуры")
        structure_layout = QVBoxLayout(structure_box)
        structure_layout.addWidget(self.structure_panel)
        self.structure_collapsible.add_widget(structure_box)
        root.addWidget(self.structure_collapsible)

        saved_theme = str(QSettings().value("ui/theme", "light"))
        self.apply_theme(saved_theme)

        self._apply_font_size(int(str(QSettings().value("ui/font_size", 11))))

        self.statusBar().showMessage(
            "Клик по строке — подсветка пары и выравнивание"
        )

    # --- Статистика ---------------------------------------------------

    def _schedule_stats_update(self, *_args) -> None:
        self._stats_timer.start()

    @staticmethod
    def _count_words(text: str) -> int:
        return len(text.split())

    @staticmethod
    def _count_paragraphs(text: str) -> int:
        """Число непустых абзацев (заголовок — отдельный абзац)."""
        count = 0
        in_paragraph = False
        in_code_block = False
        for line in text.split("\n"):
            if line.startswith("```"):
                if in_code_block:
                    if in_paragraph:
                        count += 1
                    in_paragraph = False
                    in_code_block = False
                else:
                    if in_paragraph:
                        count += 1
                    in_paragraph = True
                    in_code_block = True
                continue
            if in_code_block:
                in_paragraph = True
                continue
            if not line.strip():
                if in_paragraph:
                    count += 1
                in_paragraph = False
                continue
            if line.startswith("#"):
                hashes = len(line) - len(line.lstrip("#"))
                is_heading = (
                    1 <= hashes <= 6
                    and len(line) > hashes
                    and line[hashes].isspace()
                )
                if is_heading:
                    if in_paragraph:
                        count += 1
                    count += 1
                    in_paragraph = False
                    continue
            if not in_paragraph:
                count += 1
                in_paragraph = True
        if in_paragraph:
            count += 1
        return count

    def _update_stats(self) -> None:
        en_text = self.left_editor.toPlainText()
        ru_text = self.right_editor.toPlainText()

        en_words = self._count_words(en_text)
        ru_words = self._count_words(ru_text)
        en_chars = len(en_text)
        ru_chars = len(ru_text)

        en_paras = self._count_paragraphs(en_text)
        ru_paras = self._count_paragraphs(ru_text)
        completion = 0
        if en_paras > 0:
            completion = min(int(ru_paras / en_paras * 100), 100)

        stats = (
            f"Оригинал: {en_words:,} слов · {en_chars:,} зн. · {en_paras} абз.  |  "
            f"Перевод: {ru_words:,} слов · {ru_chars:,} зн. · {ru_paras} абз.  |  "
            f"Готово: {completion}%"
        )
        self.stats_label.setText(stats)
        self._update_cursor_position()

    def _update_cursor_position(self) -> None:
        w = self.focusWidget()
        if w is self.right_editor:
            editor = self.right_editor
            side = "Перевод"
        else:
            editor = self.left_editor
            side = "Оригинал"

        cursor = editor.textCursor()
        line = cursor.blockNumber() + 1
        col = cursor.columnNumber() + 1
        self.cursor_label.setText(f"{side}: стр. {line}, стлб. {col}")

    # --- Проверка структуры -------------------------------------------

    def _on_structure_problem(self, problem: StructureProblem) -> None:
        if problem.en_pos is not None:
            cursor = self.left_editor.textCursor()
            cursor.setPosition(problem.en_pos)
            self.left_editor.setTextCursor(cursor)
            self.left_editor.centerCursor()
            self.left_editor.paragraph_clicked.emit(
                self.left_editor.editor_idx, problem.en_pos, True
            )

        if problem.ru_pos is not None:
            cursor = self.right_editor.textCursor()
            cursor.setPosition(problem.ru_pos)
            self.right_editor.setTextCursor(cursor)
            self.right_editor.centerCursor()
            self.right_editor.paragraph_clicked.emit(
                self.right_editor.editor_idx, problem.ru_pos, True
            )

    def _schedule_structure_check(self, *_args) -> None:
        self._structure_check_timer.start()

    def _run_structure_check(self) -> None:
        en_text = self.left_editor.toPlainText()
        ru_text = self.right_editor.toPlainText()
        filters = self.structure_panel.get_filters()
        self.structure_thread.check(en_text, ru_text, filters)

    def _on_structure_check_started(self) -> None:
        self.structure_status.setText("⏳ Проверка структуры...")
        self.structure_status.setStyleSheet("color: #1a73e8; padding: 4px;")

    def _on_structure_check_finished(self, problems: list) -> None:
        self.structure_panel.update_problems(problems)

        if not problems:
            self.structure_collapsible.set_status("🟢 OK", "#188038")
            return

        has_critical = any(
            p.problem_type
            in (
                ProblemType.EMPTY_TRANSLATION,
                ProblemType.STRUCTURE_MISMATCH,
            )
            for p in problems
        )

        if has_critical:
            self.structure_collapsible.set_status(
                f"🔴 {len(problems)} проблем", "#c5221f"
            )
        else:
            self.structure_collapsible.set_status(
                f"🟡 {len(problems)} проблем", "#f9ab00"
            )

    # --- Тема ---------------------------------------------------------

    def apply_theme(self, theme: str) -> None:
        """Применяет светлую или тёмную тему ко всему приложению."""
        apply_app_theme(theme)

        self.left_collapsible.set_theme(theme)
        self.left_editor.set_theme(theme)
        self.left_outline.set_theme(theme)

        self.right_collapsible.set_theme(theme)
        self.right_editor.set_theme(theme)
        self.right_outline.set_theme(theme)

        self.structure_collapsible.set_theme(theme)
        self.structure_panel.set_theme(theme)

        self._current_theme = theme
        self._update_theme_menu()

    # --- Позиции ------------------------------------------------------

    def _editor_positions(self) -> dict:
        result = {}
        for path, editor in (
            (self._en_path, self.left_editor),
            (self._ru_path, self.right_editor),
        ):
            if not path:
                continue
            try:
                if not Path(path).is_file():
                    continue
            except OSError:
                continue
            result[str(path)] = {
                "pos": editor.textCursor().position(),
                "scroll": editor.verticalScrollBar().value(),
                "y": editor.cursorRect(editor.textCursor()).top(),
            }
        return result

    def _schedule_positions_save(self, *_args) -> None:
        if self._restoring_positions:
            return
        self._positions_timer.start()

    def _save_current_positions(self) -> None:
        if self._restoring_positions:
            return
        self._positions.update(self._editor_positions())

    def _restore_current_positions(self) -> None:
        positions = self._positions.load()
        self._restoring_positions = True
        self.left_editor._syncing = True
        self.right_editor._syncing = True
        try:
            for path, editor in (
                (self._en_path, self.left_editor),
                (self._ru_path, self.right_editor),
            ):
                if not path:
                    continue
                data = positions.get(str(path))
                if not isinstance(data, dict):
                    continue

                text_len = len(editor.toPlainText())
                pos = int(data.get("pos", 0) or 0)
                pos = max(0, min(pos, text_len))
                cursor = editor.textCursor()
                cursor.setPosition(pos)
                editor.setTextCursor(cursor)

                scrollbar = editor.verticalScrollBar()
                if "y" in data:
                    editor.scroll_cursor_to_y(cursor, int(data["y"] or 0))
                else:
                    scroll = int(data.get("scroll", 0) or 0)
                    scrollbar.setValue(
                        max(scrollbar.minimum(), min(scroll, scrollbar.maximum()))
                    )
        finally:
            self.left_editor._syncing = False
            self.right_editor._syncing = False
            self._restoring_positions = False

    def _forget_file_positions(self, paths) -> None:
        self._positions.forget(paths)

    # --- Меню ---------------------------------------------------------

    def _create_menu(self):
        menubar = self.menuBar()
        file_menu = menubar.addMenu("&Файл")

        open_action = QAction("Открыть пару…", self)
        open_action.setShortcut(QKeySequence.StandardKey.Open)
        open_action.triggered.connect(self._open_files)
        file_menu.addAction(open_action)

        save_action = QAction("Сохранить", self)
        save_action.setShortcut(QKeySequence.StandardKey.Save)
        save_action.triggered.connect(self._save_files)
        file_menu.addAction(save_action)

        save_as_action = QAction("Сохранить как…", self)
        save_as_action.setShortcut(QKeySequence.StandardKey.SaveAs)
        save_as_action.triggered.connect(self._save_files_as)
        file_menu.addAction(save_as_action)

        file_menu.addSeparator()
        meta_action = QAction("Метаданные книги (.bnf)…", self)
        meta_action.setShortcut(QKeySequence("Ctrl+M"))
        meta_action.triggered.connect(self._edit_metadata)
        file_menu.addAction(meta_action)

        self._recent_menu = file_menu.addMenu("Недавние файлы")
        self._recent.attach_menu(self._recent_menu)

        file_menu.addSeparator()
        export_pdf_action = QAction("Экспорт в PDF…", self)
        export_pdf_action.triggered.connect(lambda: self._export("pdf"))
        file_menu.addAction(export_pdf_action)

        export_epub_action = QAction("Экспорт в EPUB…", self)
        export_epub_action.triggered.connect(lambda: self._export("epub"))
        file_menu.addAction(export_epub_action)

        file_menu.addSeparator()
        quit_action = QAction("Выход", self)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        edit_menu = menubar.addMenu("&Правка")
        find_action = QAction("Найти…", self)
        find_action.setShortcut(QKeySequence.StandardKey.Find)
        find_action.triggered.connect(self._show_find)
        edit_menu.addAction(find_action)

        replace_action = QAction("Заменить…", self)
        replace_action.setShortcut(QKeySequence("Ctrl+R"))
        replace_action.triggered.connect(self._show_find_replace)
        edit_menu.addAction(replace_action)

        edit_menu.addSeparator()
        correct_action = QAction("Исправить текст (обе панели)…", self)
        correct_action.setShortcut(QKeySequence("Ctrl+Alt+L"))
        correct_action.triggered.connect(self._correct_all_text)
        edit_menu.addAction(correct_action)

        tr_menu = menubar.addMenu("&Перевод")
        google_action = QAction("Открыть в Google Chrome…", self)
        google_action.triggered.connect(lambda: self._open_in_translator("google"))
        tr_menu.addAction(google_action)

        yandex_action = QAction("Открыть в Yandex Browser…", self)
        yandex_action.triggered.connect(lambda: self._open_in_translator("yandex"))
        tr_menu.addAction(yandex_action)

        view_menu = menubar.addMenu("&Вид")
        theme_menu = view_menu.addMenu("Тема")

        self._theme_light_action = QAction("Светлая", self)
        self._theme_light_action.setCheckable(True)
        self._theme_light_action.triggered.connect(lambda: self.apply_theme("light"))
        theme_menu.addAction(self._theme_light_action)

        self._theme_dark_action = QAction("Тёмная", self)
        self._theme_dark_action.setCheckable(True)
        self._theme_dark_action.triggered.connect(lambda: self.apply_theme("dark"))
        theme_menu.addAction(self._theme_dark_action)

        self._theme_group = QActionGroup(self)
        self._theme_group.addAction(self._theme_light_action)
        self._theme_group.addAction(self._theme_dark_action)
        self._theme_group.setExclusive(True)

        view_menu.addSeparator()
        settings_action = QAction("Настройки…", self)
        settings_action.setShortcut(QKeySequence.StandardKey.Preferences)
        settings_action.triggered.connect(self._open_settings)
        view_menu.addAction(settings_action)

    def _update_theme_menu(self) -> None:
        self._theme_light_action.setChecked(self._current_theme == "light")
        self._theme_dark_action.setChecked(self._current_theme == "dark")

    def _apply_font_size(self, size: int) -> None:
        self._font_size = max(8, min(32, int(size)))
        for editor in self.editors:
            editor.set_font_size(self._font_size)
        QSettings().setValue("ui/font_size", self._font_size)

    def _open_settings(self) -> None:
        open_font_size_dialog(self, self._font_size, self._apply_font_size)

    # --- Правка -------------------------------------------------------

    def _correct_all_text(self) -> None:
        """Применить нормализацию ко всему тексту обеих панелей."""
        en_path = self._en_path or (
            Path(str(self.current_file_base) + ".en.md")
            if self.current_file_base
            else Path("document.en.md")
        )
        ru_path = self._ru_path or (
            Path(str(self.current_file_base) + ".ru.md")
            if self.current_file_base
            else Path("document.ru.md")
        )

        en_text = self.left_editor.toPlainText()
        ru_text = self.right_editor.toPlainText()
        new_en = normalize_text(en_text, en_path)
        new_ru = normalize_text(ru_text, ru_path)

        self.left_editor._syncing = True
        self.right_editor._syncing = True
        was_en_modified = self.left_editor.document().isModified()
        was_ru_modified = self.right_editor.document().isModified()
        try:
            en_state = self.left_editor.capture_cursor_state()
            ru_state = self.right_editor.capture_cursor_state()

            self.left_editor.setPlainText(new_en)
            self.right_editor.setPlainText(new_ru)

            self.left_editor.restore_cursor_state(en_state)
            self.right_editor.restore_cursor_state(ru_state)
        finally:
            self.left_editor._syncing = False
            self.right_editor._syncing = False

        self.left_editor.document().setModified(was_en_modified or new_en != en_text)
        self.right_editor.document().setModified(was_ru_modified or new_ru != ru_text)
        self.left_outline.rebuild(new_en)
        self.right_outline.rebuild(new_ru)
        self._update_active_heading(self.left_editor, self.left_outline)
        self._update_active_heading(self.right_editor, self.right_outline)
        self._update_title()
        self.statusBar().showMessage("Текст исправлен (обе панели)", 4000)

    def _show_find(self) -> None:
        self._open_find_dialog(replace_mode=False)

    def _show_find_replace(self) -> None:
        self._open_find_dialog(replace_mode=True)

    def _open_find_dialog(self, replace_mode: bool = True) -> None:
        if not hasattr(self, "_find_dlg") or self._find_dlg is None:
            self._find_dlg = FindReplaceDialog(
                self, lambda: list(self.editors), multi=True
            )
        dlg = self._find_dlg

        # запомнить активную панель до открытия диалога
        w = self.focusWidget()
        if w is self.right_editor:
            dlg._active_editor = self.right_editor
        elif w is self.left_editor:
            dlg._active_editor = self.left_editor
        elif dlg._active_editor is None:
            dlg._active_editor = self.left_editor

        if isinstance(w, CodeEditor) and w.textCursor().hasSelection():
            sel = w.textCursor().selectedText().replace(chr(0x2029), chr(10))
            if sel and chr(10) not in sel:
                dlg.find_edit.setEditText(sel)

        dlg.set_replace_mode(replace_mode)
        dlg.find_edit.setFocus()
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    # --- Перевод ------------------------------------------------------

    def _ensure_en_file(self) -> Path | None:
        """Сохраняет текущий оригинал в .en.md и возвращает путь."""
        en_text = self.left_editor.toPlainText()
        if not en_text.strip():
            QMessageBox.warning(self, "Перевод", "Оригинал (.en.md) пуст.")
            return None

        if self._en_path is not None:
            try:
                self._en_path.write_text(en_text, encoding="utf-8")
                self.left_editor.document().setModified(False)
                self._refresh_disk_fingerprint("en")
                self._update_file_watcher()
                self._update_file_labels()
                return self._en_path
            except Exception as e:
                QMessageBox.critical(
                    self, "Ошибка", f"Не удалось сохранить .en.md:\n{e}"
                )
                return None

        if self.current_file_base:
            p = Path(str(self.current_file_base) + ".en.md")
            try:
                p.write_text(en_text, encoding="utf-8")
                self._en_path = p
                self._refresh_disk_fingerprint("en")
                self._update_file_watcher()
                self._update_file_labels()
                return p
            except Exception as e:
                QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить:\n{e}")
                return None

        # временный файл
        try:
            td = Path(tempfile.gettempdir()) / "parallel_editor"
            td.mkdir(parents=True, exist_ok=True)
            p = td / "original.en.md"
            p.write_text(en_text, encoding="utf-8")
            return p
        except Exception as e:
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось создать временный файл:\n{e}"
            )
            return None

    def _find_browser(self, service: str) -> list[str] | None:
        """Команда запуска браузера: google → Chrome, yandex → Yandex Browser.

        В macOS браузеры — это .app-пакеты, запускаемые через ``open -a``,
        поэтому пути к исполняемым файлам из Linux здесь не подходят.
        """
        if sys.platform == "darwin":
            if service == "google":
                apps = ["Google Chrome", "Chromium"]
            else:
                apps = ["Yandex Browser", "Yandex"]
            for app_name in apps:
                for base in (Path("/Applications"), Path.home() / "Applications"):
                    app = base / f"{app_name}.app"
                    if app.is_dir():
                        return ["open", "-a", str(app)]
            return None

        if service == "google":
            candidates = [
                "google-chrome-stable",
                "google-chrome",
                "chromium-browser",
                "chromium",
            ]
        else:
            candidates = [
                "yandex-browser-stable",
                "yandex-browser",
            ]
        for name in candidates:
            path = shutil.which(name)
            if path:
                return [path]
        return None

    def _open_in_translator(self, service: str) -> None:
        """Открывает .en.md в Chrome (Google) или Yandex Browser."""
        en_path = self._ensure_en_file()
        if en_path is None:
            return
        browser = self._find_browser(service)
        label = "Google Chrome" if service == "google" else "Yandex Browser"
        if browser is None:
            if service == "google":
                if sys.platform == "darwin":
                    msg = (
                        "Не найден Google Chrome (или Chromium) в /Applications.\n"
                        "Установите Google Chrome."
                    )
                else:
                    msg = (
                        "Не найден google-chrome-stable (или google-chrome / chromium).\n"
                        "Установите Google Chrome."
                    )
            else:
                if sys.platform == "darwin":
                    msg = (
                        "Не найден Yandex Browser в /Applications.\n"
                        "Установите Yandex Browser."
                    )
                else:
                    msg = (
                        "Не найден yandex-browser-stable (или yandex-browser).\n"
                        "Установите Yandex Browser."
                    )
            QMessageBox.warning(self, "Перевод", msg)
            return
        file_url = en_path.resolve().as_uri()
        try:
            subprocess.Popen(
                [*browser, file_url],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось запустить {label}:\n{e}")
            return
        self.statusBar().showMessage(f"Открыто в {label}: {en_path.name}", 5000)

    # --- Экспорт ------------------------------------------------------

    def _export(self, fmt: str) -> None:
        """Экспорт в PDF или EPUB: таблица или построчно."""
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Экспорт в {fmt.upper()}")
        layout = QVBoxLayout(dlg)

        layout.addWidget(QLabel("Формат вёрстки:"))
        radio_table = QRadioButton("Таблица: две колонки (оригинал | перевод)")
        radio_line = QRadioButton("Построчно: оригинал, затем перевод (блоками)")
        radio_table.setChecked(True)
        layout.addWidget(radio_table)
        layout.addWidget(radio_line)

        open_after = QCheckBox("Открыть после сохранения")
        open_after.setChecked(True)
        layout.addWidget(open_after)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addWidget(buttons)

        if dlg.exec() != QDialog.DialogCode.Accepted:
            return

        layout_mode = "table" if radio_table.isChecked() else "interlinear"
        should_open = open_after.isChecked()

        if fmt == "pdf":
            filt = "PDF (*.pdf)"
            default_ext = ".pdf"
        else:
            filt = "EPUB (*.epub)"
            default_ext = ".epub"

        default_name = "parallel"
        if self.current_file_base:
            default_name = Path(self.current_file_base).name
        elif self._en_path:
            default_name = self._en_path.stem.replace(".en", "")

        suffix = "_table" if layout_mode == "table" else "_lines"
        path, _ = QFileDialog.getSaveFileName(
            self,
            f"Сохранить {fmt.upper()}",
            f"{default_name}{suffix}{default_ext}",
            filt,
        )
        if not path:
            return
        if not path.lower().endswith(default_ext):
            path += default_ext

        en_text = self.left_editor.toPlainText()
        ru_text = self.right_editor.toPlainText()

        try:
            export_file(
                path, en_text, ru_text, layout=layout_mode, title=default_name
            )
        except Exception as e:
            QMessageBox.critical(self, "Ошибка экспорта", str(e))
            return

        self.statusBar().showMessage(f"Экспортировано: {path}", 5000)

        if should_open:
            url = QUrl.fromLocalFile(str(Path(path).resolve()))
            if not QDesktopServices.openUrl(url):
                try:
                    subprocess.Popen(
                        ["xdg-open", path],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        start_new_session=True,
                    )
                except Exception as e:
                    QMessageBox.warning(
                        self,
                        "Экспорт",
                        f"Файл сохранён, но не удалось открыть:\n{e}",
                    )

    # --- Синхронизация панелей ----------------------------------------

    def _sync_paragraph(
        self, editor_idx: int, pos: int, do_scroll: bool = True
    ) -> None:
        """Подсветка строки и пары; выравнивание по Y."""
        source = self.editors[editor_idx]
        target = self.editors[1 - editor_idx]
        para_idx = source.get_paragraph_index(pos)
        if para_idx < 0:
            return
        target_pos = target.get_paragraph_position(para_idx)
        if target_pos is None:
            self.statusBar().showMessage(
                f"Строка {para_idx + 1}: нет пары на другой стороне"
            )
            target.clear_line_highlight()
            return
        src_para_pos = source.get_paragraph_position(para_idx)
        source_cursor = source.textCursor()
        if src_para_pos is not None:
            source_cursor.setPosition(src_para_pos)
        source_rect = source.cursorRect(source_cursor)
        source_y = source_rect.top()
        target._syncing = True
        target_cursor = QTextCursor(target.document())
        target_cursor.setPosition(target_pos)
        target.setTextCursor(target_cursor)
        target_rect = target.cursorRect(target_cursor)
        target_y = target_rect.top()
        if do_scroll:
            diff = source_y - target_y
            if abs(diff) > 5:
                line_height = target_rect.height() if target_rect.height() > 0 else 16
                scrollbar = target.verticalScrollBar()
                # Округляем, а не отбрасываем дробную часть: иначе при большом
                # расхождении панель останавливается на строку раньше нужной
                # и выравнивается только после повторного клика.
                scroll_units = int(round(diff / line_height))
                scrollbar.setValue(scrollbar.value() - scroll_units)
        target._syncing = False
        self.statusBar().showMessage(f"Строка {para_idx + 1} выровнена", 2500)

    # --- События документа --------------------------------------------

    def _on_text_changed(self, side: str) -> None:
        if side == "en":
            if self.left_editor._syncing:
                return
            self._schedule_outline_rebuild("en")
        else:
            if self.right_editor._syncing:
                return
            self._schedule_outline_rebuild("ru")

    def _on_document_modified(self, modified: bool) -> None:
        self._update_title()
        self._update_file_labels()

    def _update_file_labels(self) -> None:
        en_mark = " *" if self.left_editor.document().isModified() else ""
        ru_mark = " *" if self.right_editor.document().isModified() else ""
        if self._en_path and self._en_path.is_file():
            self.lbl_en.setText(f"Оригинал — {self._en_path.name}{en_mark}")
        else:
            self.lbl_en.setText(f"Оригинал (.en.md){en_mark}")
        if self._ru_path and self._ru_path.is_file():
            self.lbl_ru.setText(f"Перевод — {self._ru_path.name}{ru_mark}")
        else:
            self.lbl_ru.setText(f"Перевод (.ru.md){ru_mark}")

    def _update_active_heading(
        self, editor: CodeEditor, outline: HeadingOutline
    ) -> None:
        pos = editor.textCursor().position()
        outline.highlight_for_position(pos)

    def _goto_heading(self, editor: CodeEditor, pos: int) -> None:
        """Перейти к заголовку по клику в оглавлении."""
        cursor = editor.textCursor()
        cursor.setPosition(pos)
        editor.setTextCursor(cursor)
        editor.centerCursor()
        editor.setFocus()
        editor.paragraph_clicked.emit(editor.editor_idx, pos, True)

    # --- Файлы --------------------------------------------------------

    def _open_files(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Открыть .en.md / .ru.md",
            "",
            "Markdown (*.en.md *.ru.md *.md);;All (*)",
        )
        if not file_path:
            return
        self.open_path(file_path)

    def open_path(self, file_path: str) -> None:
        """Открыть файл по пути (из диалога, аргументов или Finder)."""
        if not file_path:
            return

        self._save_current_positions()

        p = Path(file_path)
        if not p.is_file():
            QMessageBox.warning(
                self,
                "Файл не найден",
                f"Не удалось открыть файл:\n{file_path}",
            )
            return

        if file_path.endswith(".en.md"):
            base = file_path[:-6]
            self._en_path = p
            self._ru_path = Path(base + ".ru.md")
        elif file_path.endswith(".ru.md"):
            base = file_path[:-6]
            self._ru_path = p
            self._en_path = Path(base + ".en.md")
        else:
            base = None
            self._en_path = p
            self._ru_path = (
                p.with_name(p.name[:-3] + ".ru.md")
                if p.name.endswith(".md")
                else None
            )

        self.current_file_base = base
        self._load_file()
        self._recent.add(str(p))

    def _load_file(self) -> None:
        self.left_editor._syncing = True
        self.right_editor._syncing = True

        en_path = (
            Path(self.current_file_base + ".en.md")
            if self.current_file_base
            else self._en_path
        )
        ru_path = (
            Path(self.current_file_base + ".ru.md")
            if self.current_file_base
            else self._ru_path
        )

        en_text = ""
        if en_path and en_path.exists():
            en_text = en_path.read_text(encoding="utf-8")
            self.left_editor.setPlainText(en_text)
            self._en_path = en_path
            self.left_editor.document().setModified(False)
        else:
            self.left_editor.setPlainText("")
            self.left_editor.document().setModified(False)

        ru_text = ""
        if ru_path and ru_path.exists():
            ru_text = ru_path.read_text(encoding="utf-8")
            self.right_editor.setPlainText(ru_text)
            self._ru_path = ru_path
            self.right_editor.document().setModified(False)
        else:
            self.right_editor.setPlainText("")
            self.right_editor.document().setModified(False)

        self.left_editor._syncing = False
        self.right_editor._syncing = False
        self._update_file_labels()
        self.left_outline.rebuild(en_text)
        self.right_outline.rebuild(ru_text)
        self._outline_timer_en.stop()
        self._outline_timer_ru.stop()
        self._restore_current_positions()
        self._refresh_disk_fingerprints()
        self._update_file_watcher()
        self._update_active_heading(self.left_editor, self.left_outline)
        self._update_active_heading(self.right_editor, self.right_outline)
        self._update_title()
        self.statusBar().showMessage("Файлы загружены", 2000)
        self._update_stats()
        self._stats_timer.stop()

    def _save_files(self) -> None:
        if not self.current_file_base and not self._en_path:
            self._save_files_as()
            return

        if self.current_file_base:
            en_path = Path(self.current_file_base + ".en.md")
            ru_path = Path(self.current_file_base + ".ru.md")
        else:
            en_path = self._en_path
            ru_path = self._ru_path

        try:
            if en_path:
                en_path.write_text(self.left_editor.toPlainText(), encoding="utf-8")
                self._en_path = en_path
                self.left_editor.document().setModified(False)
            if ru_path:
                ru_path.write_text(self.right_editor.toPlainText(), encoding="utf-8")
                self._ru_path = ru_path
                self.right_editor.document().setModified(False)
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить:\n{e}")
            return

        self._refresh_disk_fingerprints()
        self._update_file_watcher()
        self._update_file_labels()
        self._update_title()
        self.statusBar().showMessage("Сохранено", 2000)

    def _save_files_as(self) -> None:
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить как .en.md", "", "Markdown (*.en.md)"
        )
        if not file_path:
            return
        if file_path.endswith(".en.md"):
            base = file_path[:-6]
        else:
            base = file_path
        self.current_file_base = base
        self._save_files()

    # --- Метаданные (.bnf) --------------------------------------------

    def _bnf_path(self) -> Path | None:
        """book.en.md / book.ru.md → book.bnf"""
        if self.current_file_base:
            return Path(str(self.current_file_base) + ".bnf")
        if self._en_path:
            p = self._en_path
            name = p.name
            if name.endswith(".en.md"):
                return p.with_name(name[:-6] + ".bnf")
            return p.with_suffix(".bnf")
        return None

    def _edit_metadata(self) -> None:
        path = self._bnf_path()
        data = load_bnf(path)
        file_base_name = ""
        if self.current_file_base:
            file_base_name = Path(str(self.current_file_base)).name
        elif self._en_path:
            name = self._en_path.name
            if name.endswith(".en.md"):
                file_base_name = name[:-6]
            else:
                file_base_name = self._en_path.stem
        self.dlg = MetadataDialog(
            self,
            data=data,
            path=str(path) if path else "",
            file_base_name=file_base_name,
            default_lang="en-ru",
            show_orig_name=True,
            theme=self._current_theme,
        )
        self.dlg.finished.connect(self._on_dialog_finished)
        self.dlg.show()

    def _on_dialog_finished(self, result: int):
        if result != QDialog.DialogCode.Accepted:
            return
        path = self._bnf_path()
        if path is None:
            QMessageBox.warning(
                self,
                "Метаданные",
                "Сначала откройте или сохраните пару .en.md / .ru.md.",
            )
            return
        try:
            save_bnf(path, self.dlg.result_data())
            self.statusBar().showMessage(f"Метаданные: {path}", 4000)
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить .bnf:\n{e}")

    # --- Заголовок и выход --------------------------------------------

    def _update_title(self) -> None:
        parts = []
        if self._en_path:
            parts.append(self._en_path.name)
        if self._ru_path:
            parts.append(self._ru_path.name)
        title = "Parallel Markdown Editor"
        if parts:
            title = " | ".join(parts) + " — " + title
        if self._is_modified():
            title = "• " + title
        self.setWindowTitle(title)

    def _is_modified(self) -> bool:
        return (
            self.left_editor.document().isModified()
            or self.right_editor.document().isModified()
        )

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if (
            event.type() == QEvent.Type.ActivationChange
            and self.isActiveWindow()
            and (self._en_path or self._ru_path)
        ):
            self._file_check_timer.start()

    def closeEvent(self, event) -> None:
        self._positions_timer.stop()
        self._structure_check_timer.stop()
        if hasattr(self, "structure_thread"):
            self.structure_thread.cancel()
        self._save_current_positions()
        if self._is_modified():
            reply = QMessageBox.question(
                self,
                "Несохранённые изменения",
                "Сохранить перед выходом?",
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel,
            )
            if reply == QMessageBox.StandardButton.Save:
                self._save_files()
                event.accept()
            elif reply == QMessageBox.StandardButton.Discard:
                event.accept()
            else:
                event.ignore()
        else:
            event.accept()

    # --- Отслеживание внешних изменений файлов ------------------------

    @staticmethod
    def _side_label(side: str) -> str:
        return "Оригинал" if side == "en" else "Перевод"

    def _side_path(self, side: str) -> Path | None:
        return self._en_path if side == "en" else self._ru_path

    def _side_editor(self, side: str) -> CodeEditor:
        return self.left_editor if side == "en" else self.right_editor

    def _side_outline(self, side: str) -> HeadingOutline:
        return self.left_outline if side == "en" else self.right_outline

    @staticmethod
    def _compute_disk_fingerprint(path: Path | None) -> str | None:
        if path is None or not path.is_file():
            return None
        try:
            return hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            return None

    def _refresh_disk_fingerprint(self, side: str) -> None:
        self._disk_fingerprints[side] = self._compute_disk_fingerprint(
            self._side_path(side)
        )

    def _refresh_disk_fingerprints(self) -> None:
        for side in ("en", "ru"):
            self._refresh_disk_fingerprint(side)

    def _update_file_watcher(self) -> None:
        """Следить за обоими файлами и их каталогами."""
        wanted: set[str] = set()
        for side in ("en", "ru"):
            path = self._side_path(side)
            if path is None:
                continue
            try:
                wanted.add(str(path.parent.absolute()))
                if path.is_file():
                    wanted.add(str(path.absolute()))
            except OSError:
                continue

        watched = set(self._file_watcher.files())
        watched.update(self._file_watcher.directories())
        for path in watched - wanted:
            self._file_watcher.removePath(path)
        for path in wanted - watched:
            self._file_watcher.addPath(path)

    def _on_watched_path_changed(self, path: str) -> None:
        self._file_check_timer.start()

    def _check_external_changes(self) -> None:
        if not (self._en_path or self._ru_path):
            return

        changed: list[str] = []
        deleted: list[str] = []
        for side in ("en", "ru"):
            path = self._side_path(side)
            if path is None:
                continue

            current = self._compute_disk_fingerprint(path)
            known = self._disk_fingerprints.get(side)

            if current is None:
                if known is not None:
                    self._disk_fingerprints[side] = None
                    deleted.append(side)
                continue

            if current == known:
                continue

            self._disk_fingerprints[side] = current
            changed.append(side)

        self._update_file_watcher()

        if deleted:
            deleted_paths = [p for p in (self._side_path(s) for s in deleted) if p]
            names = ", ".join(f"«{p.name}»" for p in deleted_paths)
            if len(deleted) == 1:
                status = f"Файл удалён с диска: {names}"
                message = f"Файл {names} был удалён или перемещён.\n"
            else:
                status = f"Файлы удалены с диска: {names}"
                message = f"Файлы {names} были удалены или перемещены.\n"
            self.statusBar().showMessage(status, 5000)
            QMessageBox.warning(
                self,
                "Файл удалён",
                message
                + "Текст остался в редакторе — его можно сохранить заново.",
            )
            self._update_file_labels()
            self._update_title()

        for side in changed:
            path = self._side_path(side)
            if path is None:
                continue
            editor = self._side_editor(side)
            if editor.document().isModified():
                self._prompt_reload_external(side)
            elif self._reload_side_from_disk(side):
                self.statusBar().showMessage(
                    f"Файл изменён на диске — перечитан: {path.name}", 4000
                )

    def _reload_side_from_disk(self, side: str) -> bool:
        """Перечитать одну панель с диска, сохранив позицию курсора."""
        path = self._side_path(side)
        if path is None:
            return False
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as e:
            QMessageBox.warning(
                self,
                "Не удалось прочитать файл",
                f"Не удалось перечитать «{path}»:\n{e}",
            )
            return False

        editor = self._side_editor(side)
        outline = self._side_outline(side)
        editor._syncing = True
        try:
            cursor_state = editor.capture_cursor_state()
            editor.setPlainText(text)
            editor.restore_cursor_state(cursor_state)
        finally:
            editor._syncing = False

        editor.document().setModified(False)
        self._refresh_disk_fingerprint(side)
        self._update_file_watcher()
        outline.rebuild(text)
        if side == "en":
            self._outline_timer_en.stop()
        else:
            self._outline_timer_ru.stop()
        self._update_active_heading(editor, outline)
        self._update_outline_status(
            outline, self.left_collapsible if side == "en" else self.right_collapsible
        )
        self._update_file_labels()
        self._update_title()
        self._update_stats()
        self._stats_timer.stop()
        return True

    def _prompt_reload_external(self, side: str) -> None:
        path = self._side_path(side)
        if path is None:
            return
        label = self._side_label(side)
        box = QMessageBox(self)
        box.setWindowTitle("Файл изменён на диске")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(f"{label} «{path.name}» был изменён другой программой.")
        box.setInformativeText(
            "Перезагрузить его с диска?\n"
            "Несохранённые изменения в редакторе будут потеряны."
        )
        reload_btn = box.addButton("Перезагрузить", QMessageBox.ButtonRole.AcceptRole)
        keep_btn = box.addButton(
            "Оставить мою версию", QMessageBox.ButtonRole.RejectRole
        )
        box.setDefaultButton(keep_btn)
        box.exec()
        if box.clickedButton() is reload_btn:
            if self._reload_side_from_disk(side):
                self.statusBar().showMessage(
                    f"Перечитан с диска: {path.name}", 3000
                )

    # --- Оглавления ---------------------------------------------------

    def _schedule_outline_rebuild(self, side: str) -> None:
        if side == "en":
            self._outline_timer_en.start()
        else:
            self._outline_timer_ru.start()

    def _rebuild_left_outline(self) -> None:
        text = self.left_editor.toPlainText()
        self.left_outline.rebuild(text)
        self._update_active_heading(self.left_editor, self.left_outline)
        self._update_outline_status(self.left_outline, self.left_collapsible)

    def _rebuild_right_outline(self) -> None:
        text = self.right_editor.toPlainText()
        self.right_outline.rebuild(text)
        self._update_active_heading(self.right_editor, self.right_outline)
        self._update_outline_status(self.right_outline, self.right_collapsible)

    def _update_outline_status(
        self, outline: HeadingOutline, collapsible: CollapsibleWidget
    ) -> None:
        count = outline.heading_count()
        if count == 0:
            collapsible.set_status("нет заголовков", "#888888")
        else:
            collapsible.set_status(f"▼ {count}", "#1a73e8")


def main():
    app = FileOpenApplication(sys.argv)
    app.setStyle("Fusion")
    app.setOrganizationName("Paralline")
    app.setApplicationName("Paralline")
    window = ParallelEditor()
    app.set_window(window)
    window.show()

    for file_path in sys.argv[1:]:
        if not file_path.startswith("-"):
            window.open_path(file_path)
            break

    sys.exit(app.exec())


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Markdown Editor — однопанельный редактор Markdown.

Собран из общих модулей пакета ``common``. Запуск::

    python md_editor.py [файл.md]
"""

from __future__ import annotations

import hashlib
import subprocess
import sys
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
)
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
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


class MarkdownEditor(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Markdown Editor")
        self.resize(1200, 800)
        self._current_theme = "light"
        self._font_size = 11

        self._file_path: Path | None = None
        self._restoring_positions = False

        self._positions = FilePositions()
        self._recent = RecentFiles(
            on_open=self.open_path,
            on_forget_positions=self._forget_file_positions,
            on_clear_positions=self._positions.clear,
            parent=self,
        )

        # Debounce для сохранения позиции курсора/скролла
        self._positions_timer = QTimer()
        self._positions_timer.setSingleShot(True)
        self._positions_timer.setInterval(500)
        self._positions_timer.timeout.connect(self._save_current_positions)

        # Debounce для оглавления
        self._outline_timer = QTimer()
        self._outline_timer.setSingleShot(True)
        self._outline_timer.setInterval(1000)
        self._outline_timer.timeout.connect(self._rebuild_outline)

        # Debounce для статистики: полный проход по тексту на файлах
        # в сотни тысяч строк занимает сотни миллисекунд.
        self._stats_timer = QTimer()
        self._stats_timer.setSingleShot(True)
        self._stats_timer.setInterval(400)
        self._stats_timer.timeout.connect(self._update_text_stats)

        # Отслеживание изменений файла на диске другой программой.
        self._disk_fingerprint: str | None = None
        self._file_watcher = QFileSystemWatcher(self)
        self._file_watcher.fileChanged.connect(self._on_watched_path_changed)
        self._file_watcher.directoryChanged.connect(self._on_watched_path_changed)
        self._file_check_timer = QTimer(self)
        self._file_check_timer.setSingleShot(True)
        self._file_check_timer.setInterval(300)
        self._file_check_timer.timeout.connect(self._check_external_change)

        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(2)

        self.outline = HeadingOutline()
        self.collapsible = CollapsibleWidget(
            "Оглавление",
            settings_key="outline",
            orientation="vertical",
        )
        self.collapsible.add_widget(self.outline)
        self.collapsible.setMinimumWidth(0)
        self.collapsible.setMaximumWidth(252)

        self.editor = CodeEditor()

        root.addWidget(self.collapsible, 0)
        root.addWidget(self.editor, 1)

        self.editor.document().contentsChange.connect(self._on_text_changed)
        self.editor.document().modificationChanged.connect(self._on_document_modified)
        self.editor.cursorPositionChanged.connect(self._update_active_heading)
        self.outline.heading_activated.connect(self._goto_heading)

        # Сохранять позицию курсора/скролла (с debounce)
        self.editor.cursorPositionChanged.connect(self._schedule_positions_save)
        self.editor.verticalScrollBar().valueChanged.connect(
            self._schedule_positions_save
        )

        self._setup_status_bar()
        self._create_menu()

        # Применяем сохранённую тему
        saved_theme = str(QSettings().value("ui/theme", "light"))
        self.apply_theme(saved_theme)

        # Применяем сохранённый размер текста
        self._apply_font_size(int(str(QSettings().value("ui/font_size", 11))))

    # --- Тема ---------------------------------------------------------

    def apply_theme(self, theme: str) -> None:
        """Применяет светлую или тёмную тему ко всему приложению."""
        apply_app_theme(theme)

        self.collapsible.set_theme(theme)
        self.editor.set_theme(theme)
        self.outline.set_theme(theme)
        self._update_status_bar_theme()

        self._current_theme = theme
        self._update_theme_menu()

    # --- Позиции ------------------------------------------------------

    def _editor_position(self) -> dict | None:
        """Текущая позиция редактора для открытого файла."""
        if not self._file_path:
            return None
        try:
            if not self._file_path.is_file():
                return None
        except OSError:
            return None
        return {
            "pos": self.editor.textCursor().position(),
            "scroll": self.editor.verticalScrollBar().value(),
            "y": self.editor.cursorRect(self.editor.textCursor()).top(),
        }

    def _schedule_positions_save(self, *_args) -> None:
        if self._restoring_positions:
            return
        self._positions_timer.start()

    def _save_current_positions(self) -> None:
        if self._restoring_positions:
            return
        position = self._editor_position()
        if position is None:
            return
        self._positions.update({str(self._file_path): position})

    def _restore_current_positions(self) -> None:
        if not self._file_path:
            return
        data = self._positions.load().get(str(self._file_path))
        if not isinstance(data, dict):
            return

        self._restoring_positions = True
        try:
            text_len = len(self.editor.toPlainText())
            pos = int(data.get("pos", 0) or 0)
            pos = max(0, min(pos, text_len))
            cursor = self.editor.textCursor()
            cursor.setPosition(pos)
            self.editor.setTextCursor(cursor)

            scrollbar = self.editor.verticalScrollBar()
            if "y" in data:
                self.editor.scroll_cursor_to_y(cursor, int(data["y"] or 0))
            else:
                scroll = int(data.get("scroll", 0) or 0)
                scrollbar.setValue(
                    max(scrollbar.minimum(), min(scroll, scrollbar.maximum()))
                )
        finally:
            self._restoring_positions = False

    def _forget_file_positions(self, paths) -> None:
        self._positions.forget(paths)

    # --- Статус-бар ---------------------------------------------------

    def _setup_status_bar(self) -> None:
        status_bar = QStatusBar()
        self.setStatusBar(status_bar)

        self._lbl_position = QLabel()
        self._lbl_position.setMinimumWidth(160)

        self._lbl_words = QLabel()
        self._lbl_words.setMinimumWidth(120)

        self._lbl_chars = QLabel()
        self._lbl_chars.setMinimumWidth(160)

        self._lbl_reading_time = QLabel()
        self._lbl_reading_time.setMinimumWidth(120)

        status_bar.addPermanentWidget(self._lbl_position)
        status_bar.addPermanentWidget(self._make_separator())
        status_bar.addPermanentWidget(self._lbl_words)
        status_bar.addPermanentWidget(self._make_separator())
        status_bar.addPermanentWidget(self._lbl_chars)
        status_bar.addPermanentWidget(self._make_separator())
        status_bar.addPermanentWidget(self._lbl_reading_time)

        self.editor.cursorPositionChanged.connect(self._update_position_info)
        self.editor.document().contentsChange.connect(self._schedule_stats_update)

        self._update_status_bar_theme()
        self._update_position_info()
        self._update_text_stats()

    def _make_separator(self) -> QLabel:
        return QLabel("|")

    def _update_status_bar_theme(self) -> None:
        sep_color = "#555555" if self._current_theme == "dark" else "#bbbbbb"
        sep_style = f"color: {sep_color}; padding: 0 4px;"

        for label in (
            self._lbl_position,
            self._lbl_words,
            self._lbl_chars,
            self._lbl_reading_time,
        ):
            label.setStyleSheet("padding: 0 4px;")

        layout = self.statusBar().layout()
        if layout:
            for i in range(layout.count()):
                item = layout.itemAt(i)
                if item:
                    widget = item.widget()
                    if widget and isinstance(widget, QLabel) and widget.text() == "|":
                        widget.setStyleSheet(sep_style)

    def _update_position_info(self) -> None:
        cursor = self.editor.textCursor()
        line = cursor.blockNumber() + 1
        col = cursor.columnNumber() + 1
        self._lbl_position.setText(f"Строка {line}, Столбец {col}")

    def _schedule_stats_update(self, *_args) -> None:
        self._stats_timer.start()

    def _update_text_stats(self) -> None:
        text = self.editor.toPlainText()

        total_chars = len(text)
        chars_no_spaces = (
            total_chars - text.count(" ") - text.count("\n") - text.count("\t")
        )
        word_count = len(text.split())

        reading_minutes = max(1, round(word_count / 200)) if word_count > 0 else 0

        self._lbl_words.setText(f"Слов: {word_count:,}".replace(",", " "))
        self._lbl_chars.setText(
            f"Символов: {total_chars:,} / {chars_no_spaces:,}".replace(",", " ")
        )

        if word_count == 0:
            self._lbl_reading_time.setText("Чтение: —")
        elif reading_minutes < 60:
            self._lbl_reading_time.setText(f"~{reading_minutes} мин чтения")
        else:
            hours = reading_minutes // 60
            mins = reading_minutes % 60
            self._lbl_reading_time.setText(f"~{hours} ч {mins} мин чтения")

    # --- Меню ---------------------------------------------------------

    def _create_menu(self):
        menubar = self.menuBar()
        file_menu = menubar.addMenu("&Файл")

        open_action = QAction("Открыть…", self)
        open_action.setShortcut(QKeySequence.StandardKey.Open)
        open_action.triggered.connect(self._open_file)
        file_menu.addAction(open_action)

        save_action = QAction("Сохранить", self)
        save_action.setShortcut(QKeySequence.StandardKey.Save)
        save_action.triggered.connect(self._save_file)
        file_menu.addAction(save_action)

        save_as_action = QAction("Сохранить как…", self)
        save_as_action.setShortcut(QKeySequence.StandardKey.SaveAs)
        save_as_action.triggered.connect(self._save_file_as)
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
        correct_action = QAction("Исправить текст…", self)
        correct_action.setShortcut(QKeySequence("Ctrl+Alt+L"))
        correct_action.triggered.connect(self._correct_text)
        edit_menu.addAction(correct_action)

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
        self.editor.set_font_size(self._font_size)
        QSettings().setValue("ui/font_size", self._font_size)

    def _open_settings(self) -> None:
        open_font_size_dialog(self, self._font_size, self._apply_font_size)

    # --- Правка -------------------------------------------------------

    def _correct_text(self) -> None:
        cursor_state = self.editor.capture_cursor_state()

        text = self.editor.toPlainText()
        path = self._file_path or Path("document.md")
        was_modified = self.editor.document().isModified()
        new_text = normalize_text(text, path)

        self.editor.setPlainText(new_text)
        self.editor.document().setModified(was_modified or new_text != text)
        self.editor.restore_cursor_state(cursor_state)

        self._update_title()
        self.outline.rebuild(new_text)
        self._outline_timer.stop()
        self._update_active_heading()
        self.statusBar().showMessage("Текст исправлен", 4000)

    def _show_find(self) -> None:
        self._open_find_dialog(replace_mode=False)

    def _show_find_replace(self) -> None:
        self._open_find_dialog(replace_mode=True)

    def _open_find_dialog(self, replace_mode: bool = True) -> None:
        if not hasattr(self, "_find_dlg") or self._find_dlg is None:
            self._find_dlg = FindReplaceDialog(self, lambda: [self.editor])
        dlg = self._find_dlg

        if self.editor.textCursor().hasSelection():
            sel = self.editor.textCursor().selectedText().replace(chr(0x2029), chr(10))
            if sel and chr(10) not in sel:
                dlg.find_edit.setEditText(sel)

        dlg.set_replace_mode(replace_mode)
        dlg.find_edit.setFocus()
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    # --- Экспорт ------------------------------------------------------

    def _export(self, fmt: str) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Экспорт в {fmt.upper()}")
        layout = QVBoxLayout(dlg)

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

        should_open = open_after.isChecked()

        if fmt == "pdf":
            filt = "PDF (*.pdf)"
            default_ext = ".pdf"
        else:
            filt = "EPUB (*.epub)"
            default_ext = ".epub"

        default_name = "document"
        if self._file_path:
            default_name = self._file_path.stem

        path, _ = QFileDialog.getSaveFileName(
            self,
            f"Сохранить {fmt.upper()}",
            f"{default_name}{default_ext}",
            filt,
        )
        if not path:
            return
        if not path.lower().endswith(default_ext):
            path += default_ext

        text = self.editor.toPlainText()

        try:
            export_file(path, text, title=default_name)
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

    # --- События документа --------------------------------------------

    def _on_text_changed(self, *_args) -> None:
        self._outline_timer.start()
        self._update_title()

    def _on_document_modified(self, modified: bool) -> None:
        self._update_title()

    def _update_active_heading(self) -> None:
        pos = self.editor.textCursor().position()
        self.outline.highlight_for_position(pos)

    def _goto_heading(self, pos: int) -> None:
        cursor = self.editor.textCursor()
        cursor.setPosition(pos)
        self.editor.setTextCursor(cursor)
        self.editor.centerCursor()
        self.editor.setFocus()

    # --- Файлы --------------------------------------------------------

    def _open_file(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Открыть Markdown",
            "",
            "Markdown (*.md);;All (*)",
        )
        if not file_path:
            return
        self.open_path(file_path)

    def open_path(self, file_path: str) -> None:
        """Открыть файл по пути (из диалога, аргументов или Finder)."""
        if not file_path:
            return

        p = Path(file_path)
        if not p.is_file():
            QMessageBox.warning(
                self,
                "Файл не найден",
                f"Не удалось открыть файл:\n{file_path}",
            )
            return

        self._save_current_positions()

        self._file_path = p
        self._load_file()
        self._recent.add(str(p))

    def _load_file(self) -> None:
        if self._file_path and self._file_path.exists():
            text = self._file_path.read_text(encoding="utf-8")
            self.editor.setPlainText(text)
            self.editor.document().setModified(False)
            self.outline.rebuild(text)
            self._outline_timer.stop()
            self._update_active_heading()
            self._update_title()
            self.statusBar().showMessage(f"Открыт: {self._file_path.name}", 2000)
        else:
            self.editor.setPlainText("")
            self.editor.document().setModified(False)
            self.outline.rebuild("")
            self._outline_timer.stop()
            self._update_title()
        self._refresh_disk_fingerprint()
        self._update_file_watcher()
        self._restore_current_positions()
        self.editor.highlighter.refresh_active_block()
        self.editor.setFocus()

    def _save_file(self) -> None:
        if not self._file_path:
            self._save_file_as()
            return

        try:
            self._file_path.write_text(self.editor.toPlainText(), encoding="utf-8")
            self.editor.document().setModified(False)
            self._refresh_disk_fingerprint()
            self._update_file_watcher()
            self._update_title()
            self.statusBar().showMessage(f"Сохранено: {self._file_path.name}", 2000)
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить:\n{e}")

    def _save_file_as(self) -> None:
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить как", "", "Markdown (*.md)"
        )
        if not file_path:
            return
        if not file_path.endswith(".md"):
            file_path += ".md"
        self._file_path = Path(file_path)
        self._save_file()
        if self._file_path:
            self._save_current_positions()

    # --- Отслеживание внешних изменений файла -------------------------

    def _compute_disk_fingerprint(self) -> str | None:
        if not self._file_path or not self._file_path.is_file():
            return None
        try:
            return hashlib.sha256(self._file_path.read_bytes()).hexdigest()
        except OSError:
            return None

    def _refresh_disk_fingerprint(self) -> None:
        self._disk_fingerprint = self._compute_disk_fingerprint()

    def _update_file_watcher(self) -> None:
        """Следить за файлом и его каталогом (на случай атомарной замены)."""
        wanted_file: str | None = None
        wanted_dir: str | None = None
        if self._file_path:
            wanted_dir = str(self._file_path.parent.absolute())
            if self._file_path.exists():
                wanted_file = str(self._file_path.absolute())

        for path in self._file_watcher.files():
            if path != wanted_file:
                self._file_watcher.removePath(path)
        if wanted_file and wanted_file not in self._file_watcher.files():
            self._file_watcher.addPath(wanted_file)

        for path in self._file_watcher.directories():
            if path != wanted_dir:
                self._file_watcher.removePath(path)
        if wanted_dir and wanted_dir not in self._file_watcher.directories():
            self._file_watcher.addPath(wanted_dir)

    def _on_watched_path_changed(self, path: str) -> None:
        self._file_check_timer.start()

    def _check_external_change(self) -> None:
        if not self._file_path:
            return

        current = self._compute_disk_fingerprint()
        if current is None:
            if self._disk_fingerprint is not None:
                self._disk_fingerprint = None
                name = self._file_path.name
                self.statusBar().showMessage(f"Файл удалён с диска: {name}", 5000)
                QMessageBox.warning(
                    self,
                    "Файл удалён",
                    f"Файл «{name}» был удалён или перемещён.\n"
                    "Текущий текст остался в редакторе — его можно сохранить заново.",
                )
            return

        if current == self._disk_fingerprint:
            self._update_file_watcher()
            return

        self._disk_fingerprint = current
        self._update_file_watcher()

        if self.editor.document().isModified():
            self._prompt_reload_external()
        else:
            if self._reload_from_disk():
                self.statusBar().showMessage(
                    f"Файл изменён на диске — перечитан: {self._file_path.name}", 4000
                )

    def _reload_from_disk(self) -> bool:
        try:
            self._load_file()
            return True
        except (OSError, UnicodeError) as e:
            QMessageBox.warning(
                self,
                "Не удалось прочитать файл",
                f"Не удалось перечитать «{self._file_path}»:\n{e}",
            )
            return False

    def _prompt_reload_external(self) -> None:
        name = self._file_path.name if self._file_path else ""
        box = QMessageBox(self)
        box.setWindowTitle("Файл изменён на диске")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(f"Файл «{name}» был изменён другой программой.")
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
            if self._reload_from_disk():
                self.statusBar().showMessage(f"Перечитан с диска: {name}", 3000)

    # --- Метаданные (.bnf) --------------------------------------------

    def _bnf_path(self) -> Path | None:
        """document.md → document.bnf"""
        if self._file_path:
            return self._file_path.with_suffix(".bnf")
        return None

    def _edit_metadata(self) -> None:
        path = self._bnf_path()
        data = load_bnf(path)
        file_base_name = ""
        if self._file_path:
            file_base_name = Path(str(self._file_path)).name
        self.dlg = MetadataDialog(
            self,
            data=data,
            path=str(path) if path else "",
            file_base_name=file_base_name,
            default_lang="ru",
            show_orig_name=False,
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
                "Сначала откройте или сохраните файл .md.",
            )
            return
        try:
            save_bnf(path, self.dlg.result_data())
            self.statusBar().showMessage(f"Метаданные: {path}", 4000)
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить .bnf:\n{e}")

    # --- Заголовок и выход --------------------------------------------

    def _update_title(self) -> None:
        if self._file_path:
            title = f"{self._file_path.name} — Markdown Editor"
        else:
            title = "Markdown Editor"
        if self.editor.document().isModified():
            title = "• " + title
        self.setWindowTitle(title)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if (
            event.type() == QEvent.Type.ActivationChange
            and self.isActiveWindow()
            and self._file_path
        ):
            self._file_check_timer.start()

    def closeEvent(self, event) -> None:
        self._positions_timer.stop()
        self._save_current_positions()
        if self.editor.document().isModified():
            reply = QMessageBox.question(
                self,
                "Несохранённые изменения",
                "Сохранить перед выходом?",
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel,
            )
            if reply == QMessageBox.StandardButton.Save:
                self._save_file()
                event.accept()
            elif reply == QMessageBox.StandardButton.Discard:
                event.accept()
            else:
                event.ignore()
        else:
            event.accept()

    # --- Оглавление ---------------------------------------------------

    def _rebuild_outline(self) -> None:
        self.outline.rebuild(self.editor.toPlainText())
        self._update_active_heading()
        self._update_outline_status(self.collapsible)

    def _update_outline_status(self, collapsible: CollapsibleWidget) -> None:
        count = self.outline.heading_count()
        if count == 0:
            collapsible.set_status("нет заголовков", "#888888")
        else:
            collapsible.set_status(f"▼ {count}", "#1a73e8")


def main():
    app = FileOpenApplication(sys.argv)
    app.setStyle("Fusion")
    app.setOrganizationName("MarkdownEditor")
    app.setApplicationName("MarkdownEditor")
    window = MarkdownEditor()
    app.set_window(window)
    window.show()

    for file_path in sys.argv[1:]:
        if not file_path.startswith("-"):
            window.open_path(file_path)
            break

    sys.exit(app.exec())


if __name__ == "__main__":
    main()

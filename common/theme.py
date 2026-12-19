"""Применение светлой и тёмной темы ко всему приложению."""

from __future__ import annotations

from PySide6.QtCore import QSettings
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication


def apply_app_theme(theme: str) -> None:
    """Применить палитру и стили приложения.

    Кастомные виджеты (редактор, оглавление, панели) получают тему отдельно
    через собственные ``set_theme`` — это делает окно.
    """
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        return

    app.setStyle("Fusion")

    if theme == "dark":
        palette = QPalette()
        palette.setColor(QPalette.ColorRole.Window, QColor(53, 53, 53))
        palette.setColor(QPalette.ColorRole.WindowText, QColor(255, 255, 255))
        palette.setColor(QPalette.ColorRole.Base, QColor(35, 35, 35))
        palette.setColor(QPalette.ColorRole.AlternateBase, QColor(53, 53, 53))
        palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(25, 25, 25))
        palette.setColor(QPalette.ColorRole.ToolTipText, QColor(255, 255, 255))
        palette.setColor(QPalette.ColorRole.Text, QColor(255, 255, 255))
        palette.setColor(QPalette.ColorRole.Button, QColor(53, 53, 53))
        palette.setColor(QPalette.ColorRole.ButtonText, QColor(255, 255, 255))
        palette.setColor(QPalette.ColorRole.BrightText, QColor(255, 0, 0))
        palette.setColor(QPalette.ColorRole.Link, QColor(42, 130, 218))
        palette.setColor(QPalette.ColorRole.Highlight, QColor(42, 130, 218))
        palette.setColor(QPalette.ColorRole.HighlightedText, QColor(35, 35, 35))
        palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(150, 150, 150))
        palette.setColor(
            QPalette.ColorGroup.Disabled,
            QPalette.ColorRole.Text,
            QColor(128, 128, 128),
        )
        palette.setColor(
            QPalette.ColorGroup.Disabled,
            QPalette.ColorRole.ButtonText,
            QColor(128, 128, 128),
        )
        palette.setColor(
            QPalette.ColorGroup.Disabled,
            QPalette.ColorRole.WindowText,
            QColor(128, 128, 128),
        )
        app.setPalette(palette)
        app.setStyleSheet(
            """
            QToolTip { color: #ffffff; background-color: #2b2b2b; border: 1px solid #555555; padding: 4px; }
            QMenuBar { background-color: #353535; color: #ffffff; }
            QMenuBar::item:selected { background-color: #505050; }
            QMenu { background-color: #353535; color: #ffffff; border: 1px solid #555555; }
            QMenu::item:selected { background-color: #2a82da; }
            QStatusBar { background-color: #252526; color: #cccccc; }
            QScrollBar:vertical { background: #1e1e1e; width: 10px; margin: 0 }
            QScrollBar::handle:vertical { background: #3c3c3c; min-height: 20px; border-radius: 5px; }
            QScrollBar::handle:vertical:hover { background: #505050; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
            QScrollBar:horizontal { background: #1e1e1e; height: 10px; margin: 0 }
            QScrollBar::handle:horizontal { background: #3c3c3c; min-width: 20px; border-radius: 5px; }
            QScrollBar::handle:horizontal:hover { background: #505050; }
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
            """
        )
    else:
        # На macOS в тёмном системном режиме standardPalette() возвращает
        # тёмную палитру, поэтому светлую задаём явно.
        palette = QPalette()
        palette.setColor(QPalette.ColorRole.Window, QColor(239, 239, 239))
        palette.setColor(QPalette.ColorRole.WindowText, QColor(0, 0, 0))
        palette.setColor(QPalette.ColorRole.Base, QColor(255, 255, 255))
        palette.setColor(QPalette.ColorRole.AlternateBase, QColor(247, 247, 247))
        palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(255, 255, 220))
        palette.setColor(QPalette.ColorRole.ToolTipText, QColor(0, 0, 0))
        palette.setColor(QPalette.ColorRole.Text, QColor(0, 0, 0))
        palette.setColor(QPalette.ColorRole.Button, QColor(239, 239, 239))
        palette.setColor(QPalette.ColorRole.ButtonText, QColor(0, 0, 0))
        palette.setColor(QPalette.ColorRole.Light, QColor(255, 255, 255))
        palette.setColor(QPalette.ColorRole.Midlight, QColor(201, 201, 201))
        palette.setColor(QPalette.ColorRole.Dark, QColor(159, 159, 159))
        palette.setColor(QPalette.ColorRole.Mid, QColor(183, 183, 183))
        palette.setColor(QPalette.ColorRole.Shadow, QColor(119, 119, 119))
        palette.setColor(QPalette.ColorRole.BrightText, QColor(255, 0, 0))
        palette.setColor(QPalette.ColorRole.Link, QColor(0, 0, 255))
        palette.setColor(QPalette.ColorRole.Highlight, QColor(48, 140, 198))
        palette.setColor(QPalette.ColorRole.HighlightedText, QColor(255, 255, 255))
        palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(128, 128, 128))
        palette.setColor(
            QPalette.ColorGroup.Disabled,
            QPalette.ColorRole.Text,
            QColor(184, 184, 184),
        )
        palette.setColor(
            QPalette.ColorGroup.Disabled,
            QPalette.ColorRole.ButtonText,
            QColor(184, 184, 184),
        )
        palette.setColor(
            QPalette.ColorGroup.Disabled,
            QPalette.ColorRole.WindowText,
            QColor(184, 184, 184),
        )
        palette.setColor(
            QPalette.ColorGroup.Disabled,
            QPalette.ColorRole.Base,
            QColor(239, 239, 239),
        )
        app.setPalette(palette)
        app.setStyleSheet(
            """
            QScrollBar:vertical { background: #f5f5f5; width: 10px; margin: 0 }
            QScrollBar::handle:vertical { background: #c8c8c8; min-height: 20px; border-radius: 5px;}
            QScrollBar::handle:vertical:hover { background: #b0b0b0; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
            QScrollBar:horizontal { background: #f5f5f5; height: 10px; margin: 0 }
            QScrollBar::handle:horizontal { background: #c8c8c8; min-width: 20px; border-radius: 5px; }
            QScrollBar::handle:horizontal:hover { background: #b0b0b0; }
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
            """
        )

    QSettings().setValue("ui/theme", theme)

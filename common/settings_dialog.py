"""Диалог настроек (размер шрифта редактора)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QSpinBox,
)


def open_font_size_dialog(parent, current_size: int, on_change) -> None:
    """Открыть диалог размера текста; ``on_change(size)`` зовётся на изменение."""
    dlg = QDialog(parent)
    dlg.setWindowTitle("Настройки")
    layout = QFormLayout(dlg)

    spin = QSpinBox(dlg)
    spin.setRange(8, 32)
    spin.setSuffix(" pt")
    spin.setValue(max(8, min(32, int(current_size))))
    spin.valueChanged.connect(on_change)
    layout.addRow("Размер текста:", spin)

    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.rejected.connect(dlg.reject)
    layout.addWidget(buttons)

    dlg.exec()

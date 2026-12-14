"""Чтение и запись метаданных книги (.bnf)."""

from __future__ import annotations

import json
from pathlib import Path

from .metadata import DEFAULT_BNF


def load_bnf(path: Path | str | None) -> dict:
    """Прочитать .bnf; при отсутствии/ошибке вернуть значения по умолчанию."""
    if path is None:
        return dict(DEFAULT_BNF)
    p = Path(path)
    if not p.exists():
        return dict(DEFAULT_BNF)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {**DEFAULT_BNF, **data}
    except Exception:
        pass
    return dict(DEFAULT_BNF)


def save_bnf(path: Path | str | None, data: dict) -> bool:
    """Записать .bnf. Возвращает False, если путь не задан."""
    if path is None:
        return False
    p = Path(path)
    p.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return True

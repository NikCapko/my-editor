#!/usr/bin/env python3
"""Сборка автономных бинарников Markdown Editor / Parallel Editor / Metadata Editor через PyInstaller.

Оба приложения живут в одном репозитории и используют общий пакет ``common``.
Скрипт выбирает, какое из них собрать, через ``--app``:

    python build.py                   # интерактивный выбор приложения
    python build.py --app md          # Markdown Editor
    python build.py --app parallel    # Parallel Editor
    python build.py --app meta        # Metadata Editor

Скрипт собирает приложение под текущую ОС:
  macOS   — dist/<APP_NAME>.app
  Windows — dist/<APP_NAME>/<APP_NAME>.exe
  Linux   — dist/<APP_NAME>/<APP_NAME>

Примеры:
    python build.py --app md --onefile     # один исполняемый файл
    python build.py --app parallel         # сборка (onedir)
    python build.py --app md --no-clean    # не очищать кэш PyInstaller

Перед сборкой установите зависимости:
    python -m pip install -r requirements.txt -r requirements-build.txt
"""

from __future__ import annotations

import argparse
import plistlib
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD_DIR = ROOT / "build"


@dataclass(frozen=True)
class AppConfig:
    """Параметры сборки конкретного приложения."""

    key: str
    app_name: str
    bundle_id: str
    entry: str
    icon_png: str
    icon_ico: str
    description: str


APPS: dict[str, AppConfig] = {
    "md": AppConfig(
        key="md",
        app_name="MDEditor",
        bundle_id="com.paralline.mdeditor",
        entry="md_editor.py",
        icon_png="icon/mdeditor.png",
        icon_ico="icon/mdeditor.ico",
        description="Markdown Editor",
    ),
    "parallel": AppConfig(
        key="parallel",
        app_name="ParallelEditor",
        bundle_id="com.paralline.parallel-editor",
        entry="parallel_editor.py",
        icon_png="icon/parallel_editor.png",
        icon_ico="icon/parallel_editor.ico",
        description="Parallel Editor",
    ),
    "meta": AppConfig(
        key="meta",
        app_name="MetadataEditor",
        bundle_id="com.paralline.metadata-editor",
        entry="metadata_editor.py",
        icon_png="icon/metadata_editor.png",
        icon_ico="icon/metadata_editor.ico",
        description="Metadata Editor",
    ),
}


def _fail(message: str) -> None:
    print(f"Ошибка: {message}", file=sys.stderr)
    raise SystemExit(1)


def _check_pyinstaller() -> None:
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        _fail(
            "PyInstaller не установлен. Установите зависимости для сборки:\n"
            f"  {sys.executable} -m pip install -r requirements-build.txt"
        )


def _make_macos_icon(cfg: AppConfig) -> Path | None:
    """Сгенерировать .icns из png-иконки (sips + iconutil)."""
    existing = ROOT / "icon" / f"{cfg.app_name}.icns"
    if existing.exists():
        return existing

    png = ROOT / cfg.icon_png
    if not png.exists():
        return None
    if shutil.which("sips") is None or shutil.which("iconutil") is None:
        print("Предупреждение: sips/iconutil не найдены, иконка не будет встроена.")
        return None

    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    iconset = BUILD_DIR / f"{cfg.app_name}.iconset"
    if iconset.exists():
        shutil.rmtree(iconset)
    iconset.mkdir()

    # iconutil ожидает имена вида icon_<N>x<N>[@2x].png
    for base in (16, 32, 128, 256, 512):
        for scale, suffix in ((1, ""), (2, "@2x")):
            side = base * scale
            out = iconset / f"icon_{base}x{base}{suffix}.png"
            subprocess.run(
                ["sips", "-z", str(side), str(side), str(png), "--out", str(out)],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

    icns = BUILD_DIR / f"{cfg.app_name}.icns"
    subprocess.run(
        ["iconutil", "-c", "icns", str(iconset), "-o", str(icns)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    shutil.rmtree(iconset, ignore_errors=True)
    return icns


def _configure_macos_bundle(app_path: Path) -> None:
    """Прописать ассоциацию .md в Info.plist и обновить подпись."""
    plist_path = app_path / "Contents" / "Info.plist"
    if not plist_path.exists():
        return

    with plist_path.open("rb") as f:
        info = plistlib.load(f)

    info["CFBundleDocumentTypes"] = [
        {
            "CFBundleTypeName": "Markdown document",
            "CFBundleTypeRole": "Editor",
            "LSHandlerRank": "Alternate",
            "CFBundleTypeExtensions": ["md", "markdown"],
            "LSItemContentTypes": ["net.daringfireball.markdown"],
        }
    ]

    with plist_path.open("wb") as f:
        plistlib.dump(info, f)

    if shutil.which("codesign") is None:
        return
    result = subprocess.run(
        ["codesign", "--force", "--deep", "--sign", "-", str(app_path)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if result.returncode == 0:
        print("Info.plist обновлён, приложение подписано (ad-hoc).")
    else:
        print("Предупреждение: не удалось повторно подписать приложение.")


def _pyinstaller_command(cfg: AppConfig, onefile: bool, clean: bool) -> list[str]:
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--windowed",
        "--name",
        cfg.app_name,
    ]
    if clean:
        cmd.append("--clean")
    if onefile:
        cmd.append("--onefile")

    # Пакет common и прочие модули лежат рядом с entry-скриптом.
    cmd += ["--paths", str(ROOT)]

    if sys.platform == "darwin":
        icon = _make_macos_icon(cfg)
        if icon is not None:
            cmd += ["--icon", str(icon)]
        cmd += ["--osx-bundle-identifier", cfg.bundle_id]
    elif sys.platform.startswith("win"):
        ico = ROOT / cfg.icon_ico
        if ico.exists():
            cmd += ["--icon", str(ico)]

    cmd.append(str(ROOT / cfg.entry))
    return cmd


def _choose_app() -> str:
    """Спросить у пользователя, какое приложение собирать."""
    keys = sorted(APPS)
    if not sys.stdin.isatty():
        # Неинтерактивный запуск (CI, пайпы) — сохраняем прежнее поведение.
        print(f"--app не указан, собираем {APPS['md'].description} (md).")
        return "md"

    print("Какое приложение собрать?")
    for index, key in enumerate(keys, start=1):
        print(f"  {index}. {APPS[key].description} ({key})")

    while True:
        try:
            answer = input("Введите номер или название [1]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            raise SystemExit(1)

        if not answer:
            return keys[0]
        if answer in keys:
            return answer
        if answer.isdigit() and 1 <= int(answer) <= len(keys):
            return keys[int(answer) - 1]
        print(f"Не понял «{answer}». Введите номер от 1 до {len(keys)} или {', '.join(keys)}.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Сборка Markdown Editor / Parallel Editor / Metadata Editor"
    )
    parser.add_argument(
        "--app",
        choices=sorted(APPS),
        default=None,
        help="какое приложение собирать (md, parallel или meta); "
        "если не указано — спросим интерактивно",
    )
    parser.add_argument(
        "--onefile",
        action="store_true",
        help="упаковать всё в один исполняемый файл (медленнее запуск)",
    )
    parser.add_argument(
        "--no-clean",
        action="store_true",
        help="не очищать кэш PyInstaller перед сборкой",
    )
    args = parser.parse_args()

    app_key = args.app or _choose_app()
    cfg = APPS[app_key]
    _check_pyinstaller()

    cmd = _pyinstaller_command(cfg, args.onefile, not args.no_clean)
    print(f"Сборка {cfg.description}:", " ".join(cmd), flush=True)
    result = subprocess.run(cmd, cwd=ROOT)
    if result.returncode != 0:
        _fail(f"PyInstaller завершился с кодом {result.returncode}")

    if sys.platform == "darwin":
        target = ROOT / "dist" / f"{cfg.app_name}.app"
        _configure_macos_bundle(target)
    elif sys.platform.startswith("win"):
        target = ROOT / "dist" / cfg.app_name / f"{cfg.app_name}.exe"
    else:
        target = ROOT / "dist" / cfg.app_name / cfg.app_name

    print(f"\nГотово: {target}")


if __name__ == "__main__":
    main()

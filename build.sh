#!/bin/bash
# Сборка приложений и установка бинарников в BINDIR (по умолчанию ~/bin).
#
#   ./build.sh md         -> $BINDIR/md_editor_qt
#   ./build.sh parallel   -> $BINDIR/paraline_qt
#   ./build.sh meta       -> $BINDIR/metadata_editor_qt
#   ./build.sh all        -> все три
#
# Использует build.py --onefile (PyInstaller), поэтому результат — один файл
# dist/<APP_NAME>, который затем копируется в целевую директорию.
# Ярлыки и файловые ассоциации ставит ./install.sh.

set -e

APP="${1:-md}"
PYTHON="${PYTHON:-.venv/bin/python}"
BINDIR="${BINDIR:-$HOME/bin}"

mkdir -p "$BINDIR"

build_one() {
    local key="$1"
    local bin_name="$2"
    local target="$3"

    "$PYTHON" build.py --app "$key" --onefile
    # Атомарная замена: перезаписать запущенный бинарник копированием нельзя,
    # а rename через mv — можно.
    cp "dist/$bin_name" "$target.tmp"
    mv -f "$target.tmp" "$target"
    echo "Установлено: $target"
}

case "$APP" in
    md)
        build_one md MDEditor "$BINDIR/md_editor_qt"
        ;;
    parallel)
        build_one parallel ParallelEditor "$BINDIR/paraline_qt"
        ;;
    meta)
        build_one meta MetadataEditor "$BINDIR/metadata_editor_qt"
        ;;
    all)
        build_one md MDEditor "$BINDIR/md_editor_qt"
        build_one parallel ParallelEditor "$BINDIR/paraline_qt"
        build_one meta MetadataEditor "$BINDIR/metadata_editor_qt"
        ;;
    *)
        echo "Использование: $0 [md|parallel|meta|all]" >&2
        exit 1
        ;;
esac

rm -rf build dist specfile 2>/dev/null || true
rm -f ./*.spec 2>/dev/null || true

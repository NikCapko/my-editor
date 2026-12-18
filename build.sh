#!/bin/bash
# Сборка одного из приложений и установка бинарника в ~/bin.
#
#   ./build.sh md         -> /home/nikolay/bin/md_editor_qt
#   ./build.sh parallel   -> /home/nikolay/bin/paraline_qt
#
# Использует build.py --onefile (PyInstaller), поэтому результат — один файл
# dist/<APP_NAME>, который затем копируется в целевую директорию.

set -e

APP="${1:-md}"
PYTHON="${PYTHON:-.venv/bin/python}"

case "$APP" in
    md)
        BIN_NAME="MDEditor"
        TARGET="/home/nikolay/bin/md_editor_qt"
        ;;
    parallel)
        BIN_NAME="ParallelEditor"
        TARGET="/home/nikolay/bin/paraline_qt"
        ;;
    *)
        echo "Использование: $0 [md|parallel]" >&2
        exit 1
        ;;
esac

"$PYTHON" build.py --app "$APP" --onefile

cp "dist/$BIN_NAME" "$TARGET"
echo "Установлено: $TARGET"

rm -rf build dist specfile 2>/dev/null || true
rm -f ./*.spec 2>/dev/null || true

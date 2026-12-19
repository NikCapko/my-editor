#!/usr/bin/env bash
# Установка приложений, ярлыков и файловых ассоциаций (Linux / XDG).
#
# Ставит три приложения: Markdown Editor, Parallel Editor и Metadata Editor,
# раскладывает бинарники в BINDIR, иконки в ICONDIR, .desktop-файлы в APPSDIR,
# а также регистрирует MIME-тип application/x-bnf и назначает ассоциации:
#
#   *.bnf          -> Metadata Editor (по умолчанию)
#   *.en.md/*.ru.md -> Parallel Editor (по умолчанию)
#   *.md/.markdown -> Markdown Editor (по умолчанию)
#
# Иконки файлов: MIME-типам назначаются иконки приложений
# (md_editor_qt, paraline_qt, metadata_editor_qt); файлы пары
# «оригинал/перевод» получают свои иконки paraline_en_qt / paraline_ru_qt.
#
# Использование:
#   ./install.sh                 # собрать и установить всё
#   ./install.sh --no-build      # только установка уже собранного
#   ./install.sh --no-assoc      # не менять ассоциации по умолчанию
#
# Переопределяемые переменные окружения:
#   BINDIR   (~/bin)   куда класть бинарники
#   APPSDIR  (~/.local/share/applications)
#   ICONROOT (~/.local/share/icons/hicolor)
#   ICONDIR  ($ICONROOT/256x256/apps)
#   MIMEDIR  (~/.local/share/mime)
#   PYTHON   (.venv/bin/python)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

BINDIR="${BINDIR:-$HOME/bin}"
APPSDIR="${APPSDIR:-$HOME/.local/share/applications}"
ICONROOT="${ICONROOT:-$HOME/.local/share/icons/hicolor}"
ICONDIR="${ICONDIR:-$ICONROOT/256x256/apps}"
MIMEDIR="${MIMEDIR:-$HOME/.local/share/mime}"
PYTHON="${PYTHON:-.venv/bin/python}"

DO_BUILD=1
DO_ASSOC=1

usage() {
    cat <<EOF
Использование: $0 [--no-build] [--no-assoc]

  --no-build   не собирать, ставить уже собранные бинарники из \$PATH/BINDIR
  --no-assoc   не назначать ассоциации по умолчанию (ярлыки всё равно ставятся)
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --no-build) DO_BUILD=0 ;;
        --no-assoc) DO_ASSOC=0 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Неизвестный аргумент: $1" >&2; usage; exit 2 ;;
    esac
    shift
done

echo "==> Каталоги"
echo "    BINDIR   = $BINDIR"
echo "    APPSDIR  = $APPSDIR"
echo "    ICONROOT = $ICONROOT"
    echo "    ICONDIR  = $ICONDIR"
echo "    MIMEDIR  = $MIMEDIR"

echo "==> Сборка и установка бинарников"
if [ "$DO_BUILD" = 1 ]; then
    BINDIR="$BINDIR" PYTHON="$PYTHON" "$SCRIPT_DIR/build.sh" all
else
    echo "    пропущено (--no-build): ожидаются готовые $BINDIR/*"
fi

for bin in md_editor_qt paraline_qt metadata_editor_qt; do
    if [ ! -x "$BINDIR/$bin" ]; then
        echo "    предупреждение: нет исполняемого $BINDIR/$bin" >&2
    fi
done

echo "==> Иконки приложений"
mkdir -p "$ICONDIR"
install -m 0644 icon/mdeditor.png "$ICONDIR/md_editor_qt.png"
install -m 0644 icon/parallel_editor.png "$ICONDIR/paraline_qt.png"
install -m 0644 icon/metadata_editor.png "$ICONDIR/metadata_editor_qt.png"

# Иконки файлов пары «оригинал/перевод»: левая половина en-ru / правая
if [ -f icon/parallel_en.png ]; then
    install -m 0644 icon/parallel_en.png "$ICONDIR/paraline_en_qt.png"
fi
if [ -f icon/parallel_ru.png ]; then
    install -m 0644 icon/parallel_ru.png "$ICONDIR/paraline_ru_qt.png"
fi

# Векторные иконки (если есть) — для чёткости в любом размере
mkdir -p "$ICONROOT/scalable/apps"
if [ -f icon/mdeditor.svg ]; then
    install -m 0644 icon/mdeditor.svg "$ICONROOT/scalable/apps/md_editor_qt.svg"
fi
if [ -f icon/parallel_editor.svg ]; then
    install -m 0644 icon/parallel_editor.svg "$ICONROOT/scalable/apps/paraline_qt.svg"
fi
if [ -f icon/metadata_editor.svg ]; then
    install -m 0644 icon/metadata_editor.svg "$ICONROOT/scalable/apps/metadata_editor_qt.svg"
fi
if [ -f icon/parallel_en.svg ]; then
    install -m 0644 icon/parallel_en.svg "$ICONROOT/scalable/apps/paraline_en_qt.svg"
fi
if [ -f icon/parallel_ru.svg ]; then
    install -m 0644 icon/parallel_ru.svg "$ICONROOT/scalable/apps/paraline_ru_qt.svg"
fi

echo "==> Ярлыки (.desktop)"
mkdir -p "$APPSDIR"
install_desktop() {
    local src="$1"
    local dst="$2"
    sed "s|@BINDIR@|$BINDIR|g" "$src" > "$dst"
    chmod 0644 "$dst"
    echo "    $dst"
}
install_desktop desktop/md-editor.desktop "$APPSDIR/md-editor.desktop"
install_desktop desktop/parallel-editor.desktop "$APPSDIR/parallel-editor.desktop"
install_desktop desktop/metadata-editor.desktop "$APPSDIR/metadata-editor.desktop"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPSDIR" 2>/dev/null || true
fi

if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
fi

echo "==> MIME-типы и иконки файлов"
mkdir -p "$MIMEDIR/packages"
install -m 0644 desktop/editors-mime.xml "$MIMEDIR/packages/paraline-editors.xml"
rm -f "$MIMEDIR/packages/paraline-bnf.xml"

# Отключаем старые определения тех же типов: они задают другие имена иконок
# и, в зависимости от порядка чтения, могут перекрыть наши.
DISABLED="$MIMEDIR/packages/disabled"
mkdir -p "$DISABLED"
for legacy in user-extension-bnf.xml user-extension-en-md.xml user-extension-ru-md.xml; do
    if [ -f "$MIMEDIR/packages/$legacy" ]; then
        mv -f "$MIMEDIR/packages/$legacy" "$DISABLED/$legacy"
        echo "    отключено конфликтующее: $legacy"
    fi
done

if command -v update-mime-database >/dev/null 2>&1; then
    update-mime-database "$MIMEDIR"
else
    echo "    update-mime-database не найден — MIME-типы не зарегистрированы."
fi

if [ "$DO_ASSOC" = 1 ]; then
    echo "==> Ассоциации по умолчанию"
    if command -v xdg-mime >/dev/null 2>&1; then
        xdg-mime default metadata-editor.desktop application/x-bnf \
            || echo "    не удалось назначить .bnf -> Metadata Editor"
        xdg-mime default parallel-editor.desktop application/x-en-markdown \
            || echo "    не удалось назначить *.en.md -> Parallel Editor"
        xdg-mime default parallel-editor.desktop application/x-ru-markdown \
            || echo "    не удалось назначить *.ru.md -> Parallel Editor"
        xdg-mime default md-editor.desktop text/markdown \
            || echo "    не удалось назначить .md -> Markdown Editor"
        xdg-mime default md-editor.desktop text/x-markdown \
            || echo "    не удалось назначить text/x-markdown -> Markdown Editor"
        echo "    *.bnf          -> Metadata Editor"
        echo "    *.en.md/*.ru.md -> Parallel Editor"
        echo "    *.md           -> Markdown Editor"
    else
        echo "    xdg-mime не найден — ассоциации по умолчанию не назначены."
    fi
else
    echo "==> Ассоциации по умолчанию пропущены (--no-assoc)"
fi

echo
echo "Готово. Если ярлыки не появились, перезапустите файловый менеджер/меню."

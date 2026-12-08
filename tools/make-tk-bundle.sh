#!/bin/sh
# Собрать каталог tk-bundle/ из установленных в системе пакетов.
#
# Нужно один раз на машине, где стоят:
#   sudo apt install -y python3-tk libtk8.6 libtcl8.6 tcl8.6 tk8.6 tk8.6-blt2.5
#
# Затем ./build.sh вшивает этот каталог в ELF, и утилита работает на чистой
# Astra Linux без python3-tk, без zenity и без интернета.
#
# Важно: версия Python должна совпадать с целевой (Astra Linux 1.8 — python3.11),
# иначе _tkinter.so не подойдёт и утилита откатится к системному tkinter.
set -eu
cd "$(dirname "$0")/.."

PYVER=$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')
SITE="/usr/lib/python$PYVER"

if [ ! -d "$SITE/tkinter" ]; then
    echo "make-tk-bundle.sh: нет $SITE/tkinter — установите python3-tk" >&2
    exit 1
fi

TKINTER_SO=$(ls "$SITE"/lib-dynload/_tkinter*.so 2>/dev/null | head -n 1 || true)
if [ -z "$TKINTER_SO" ]; then
    echo "make-tk-bundle.sh: нет _tkinter*.so — установите python3-tk" >&2
    exit 1
fi

find_lib() {
    path=$(ls /usr/lib/*/"$1" /usr/lib/"$1" 2>/dev/null | head -n 1 || true)
    if [ -z "$path" ]; then
        echo "make-tk-bundle.sh: не найдена библиотека $1 — установите пакет $2" >&2
        exit 1
    fi
    echo "$path"
}

LIBTK=$(find_lib libtk8.6.so libtk8.6)
LIBTCL=$(find_lib libtcl8.6.so libtcl8.6)
LIBBLT=$(find_lib libBLT.2.5.so.8.6 tk8.6-blt2.5)

if [ ! -d /usr/share/tcltk/tcl8.6 ] || [ ! -d /usr/share/tcltk/tk8.6 ]; then
    echo "make-tk-bundle.sh: нет /usr/share/tcltk — установите tcl8.6 и tk8.6" >&2
    exit 1
fi

rm -rf tk-bundle
mkdir -p tk-bundle/lib-dynload tk-bundle/py tk-bundle/lib tk-bundle/share

cp -L "$TKINTER_SO" tk-bundle/lib-dynload/
cp -rL "$SITE/tkinter" tk-bundle/py/tkinter
cp -L "$LIBTK" "$LIBTCL" "$LIBBLT" tk-bundle/lib/
cp -rL /usr/share/tcltk/tcl8.6 /usr/share/tcltk/tk8.6 tk-bundle/share/

# Демо-скрипты, слой совместимости Tcl 8.4 и кэш байткода утилите не нужны.
rm -rf tk-bundle/share/tk8.6/demos tk-bundle/share/tcl8.6/tcl8
find tk-bundle -name __pycache__ -type d -prune -exec rm -rf {} +

echo "tk-bundle собран: $(du -sh tk-bundle | cut -f1)"
echo "проверка: PYTHONPATH=tk-bundle/py:tk-bundle/lib-dynload \\"
echo "          LD_LIBRARY_PATH=tk-bundle/lib TCL_LIBRARY=tk-bundle/share/tcl8.6 \\"
echo "          TK_LIBRARY=tk-bundle/share/tk8.6 python3 -c 'import tkinter'"

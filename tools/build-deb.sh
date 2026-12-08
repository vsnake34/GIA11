#!/bin/sh
# Собрать .deb с ppe-hostname: бинарник в /usr/local/bin + ярлык в меню.
#
# Зачем: Linux не запускает файл без бита выполнения, а браузеры и мессенджеры
# при скачивании этот бит сбрасывают. Двойной клик по .deb открывает штатный
# установщик пакетов — специалисту не нужно ничего вводить в терминале, а после
# установки утилита появляется в меню.
#
# Использование:
#   ./build.sh                                  # сначала собрать ELF
#   tools/build-deb.sh [версия] [путь-к-бинарнику]
#
# Результат: build/ppe-hostname_<версия>_amd64.deb
set -eu
cd "$(dirname "$0")/.."

VERSION=${1:-}
BINARY=${2:-ppe-hostname}

if [ -z "$VERSION" ] && command -v git >/dev/null 2>&1; then
    VERSION=$(git describe --tags --abbrev=0 2>/dev/null || true)
    VERSION=${VERSION#v}
fi
[ -n "$VERSION" ] || VERSION=0.0.0
# Debian допускает только буквы, цифры, '.', '+', '~' и '-'
VERSION=$(printf '%s' "$VERSION" | tr -c 'A-Za-z0-9.+~-' '.' | sed 's/^\.*//;s/\.*$//')
[ -n "$VERSION" ] || VERSION=0.0.0
# версия Debian должна начинаться с цифры (на пример «main» из workflow_dispatch)
case "$VERSION" in
    [0-9]*) ;;
    *) VERSION="0.0.0+$VERSION" ;;
esac

if [ ! -f "$BINARY" ]; then
    echo "build-deb.sh: нет бинарника $BINARY — сначала соберите ./build.sh" >&2
    exit 1
fi

ROOT=build/deb
rm -rf "$ROOT"
mkdir -p "$ROOT/DEBIAN" "$ROOT/usr/local/bin" "$ROOT/usr/share/applications"

install -m 0755 "$BINARY" "$ROOT/usr/local/bin/ppe-hostname"

cat > "$ROOT/usr/share/applications/ppe-hostname.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Настройка АРМ ППЭ
Comment=Имя ПК, статический IP, прокси и сертификат ЕСПД
Exec=/usr/local/bin/ppe-hostname
Icon=preferences-system
Terminal=false
Categories=System;Settings;
Keywords=hostname;ip;proxy;сертификат;ППЭ;
EOF
chmod 0644 "$ROOT/usr/share/applications/ppe-hostname.desktop"

SIZE=$(du -sk "$ROOT/usr" | cut -f1)

cat > "$ROOT/DEBIAN/control" <<EOF
Package: ppe-hostname
Version: $VERSION
Section: admin
Priority: optional
Architecture: amd64
Installed-Size: $SIZE
Depends: python3
Maintainer: Ильин И.В. <ppe-setup@users.noreply.github.com>
Description: Настройка АРМ ППЭ (рабочее место ГИА-11)
 Утилита с графическим интерфейсом для подготовки рабочих станций ППЭ:
 имя компьютера и /etc/hosts, статический IP/DNS, Wi-Fi, прокси ЕСПД,
 сертификат ЕСПД, драйверы сканеров и МФУ, КриптоПро CSP, АРМ ГИА-11.
 .
 Рантайм Tk/Tcl вшит в бинарник: пакет python3-tk и интернет при первом
 запуске не требуются, zenity тоже не нужен.
 .
 Привилегированные действия выполняются через штатный диалог пароля (pkexec).
EOF

cat > "$ROOT/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if [ -x /usr/bin/update-desktop-database ]; then
    update-desktop-database -q /usr/share/applications || true
fi
exit 0
EOF

cat > "$ROOT/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if [ -x /usr/bin/update-desktop-database ]; then
    update-desktop-database -q /usr/share/applications || true
fi
exit 0
EOF
chmod 0755 "$ROOT/DEBIAN/postinst" "$ROOT/DEBIAN/postrm"

mkdir -p build
PACKAGE="build/ppe-hostname_${VERSION}_amd64.deb"
dpkg-deb --build --root-owner-group "$ROOT" "$PACKAGE" >/dev/null
echo "пакет: $PACKAGE ($(stat -c '%s bytes' "$PACKAGE"))"

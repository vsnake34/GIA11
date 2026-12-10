#!/bin/sh
# Наполнить локальный сервер зеркалом для АРМ ППЭ.
#
# Запускать НА СЕРВЕРЕ (Astra/Debian, root, есть интернет):
#     sudo tools/make-mirror.sh
#
# Что делает:
#   1) ставит nginx, apt-mirror, dpkg-dev;
#   2) настраивает полное зеркало репозиториев Astra Linux 1.8 (main + extended);
#   3) качает файлы магазина и драйверы в /srv/ppe/files под теми именами,
#      которые запрашивает утилита;
#   4) пишет манифест sha256 (он же проба доступности: /files/manifest.txt);
#   5) включает сайт nginx и печатает готовый конфиг для клиентов.
#
# После этого в сети достаточно, чтобы имя ppe-mirror резолвилось в этот сервер
# (DNS или /etc/hosts) — утилита найдёт зеркало сама, без настройки на АРМ.
set -eu

ROOT=${ROOT:-/srv/ppe}
ROOT=${ROOT%/}
# Утилита и apt ходят по адресам вида http://ppe-mirror/ppe/..., поэтому nginx
# должен смотреть на родителя ROOT, а «ppe» остаётся префиксом в URL.
SERVE_ROOT=$(dirname "$ROOT")
PREFIX=$(basename "$ROOT")
MIRROR=${MIRROR:-/srv/apt-mirror}
HOSTNAME_NAME=${HOSTNAME_NAME:-ppe-mirror}
ASTRA_URL=https://download.astralinux.ru/astra/stable/1.8_x86-64
STORE_URL=https://easyastra.ru/store1.8

log() { printf '\n== %s\n' "$*"; }

if [ "$(id -u)" != "0" ]; then
    echo "make-mirror.sh: запускать от root (sudo)" >&2
    exit 1
fi

log "Установка пакетов"
apt-get update
apt-get install -y --no-install-recommends nginx apt-mirror dpkg-dev ca-certificates curl

log "Настройка apt-mirror (полное зеркало Astra 1.8)"
mkdir -p "$MIRROR"
cat > /etc/apt/mirror.list <<EOF
############# config ##################
set base_path    $MIRROR
set nthreads     20
set _tilde       0
set run_postmirror 0
############# end config ##############

deb [trusted=yes] $ASTRA_URL/repository-main 1.8_x86-64 main contrib non-free non-free-firmware
deb [trusted=yes] $ASTRA_URL/repository-extended 1.8_x86-64 main contrib non-free non-free-firmware

clean $ASTRA_URL
EOF

log "Скачивание репозиториев (долго: десятки ГБ, можно прервать и продолжить)"
apt-mirror /etc/apt/mirror.list

log "Публикация: nginx + ссылка на зеркало Astra"
mkdir -p "$ROOT/astra" "$ROOT/files"
rm -rf "$ROOT/astra"
ln -sfn "$MIRROR/mirror/download.astralinux.ru/astra" "$ROOT/astra"
cat > /etc/nginx/sites-available/ppe-mirror <<EOF
server {
    listen 80;
    server_name $HOSTNAME_NAME $HOSTNAME_NAME.local _;
    root $SERVE_ROOT;
    autoindex on;
    location / { try_files \$uri \$uri/ =404; }
}
EOF
ln -sfn /etc/nginx/sites-available/ppe-mirror /etc/nginx/sites-enabled/ppe-mirror
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx

log "Скачивание файлов магазина и драйверов"
cd "$ROOT/files"
fetch() {
    url=$1
    name=$2
    if [ -s "$name" ]; then
        echo "  уже есть: $name"
    else
        echo "  качаю: $name"
        curl -fsSL --retry 3 -o "$name.part" "$url"
        mv "$name.part" "$name"
    fi
}
fetch "$STORE_URL/devcpp.deb" devcpp.deb
fetch "$STORE_URL/foxitreader.deb" foxitreader.deb
fetch "$STORE_URL/codeblocks.deb" codeblocks.deb
fetch "$STORE_URL/pycharm.deb" pycharm.deb
fetch "$STORE_URL/r7-office.deb" r7-office.deb
fetch "https://www.prink.it/images/FILES/IT/driver/Pantum-M6200-M6500-M6550-M6600-MS6000-Series-LINUX-Driver-V1-4-0-tar.gz" pantum-driver.tar.gz
fetch "http://bugs.rosalinux.ru/rosa/repo-archive/rosa13/rosa13/x86_64/non-free/libsane-panakvs-1.7.0-2-rosa13.x86_64.rpm" libsane-panakvs.rpm
fetch "http://archive.ubuntu.com/ubuntu/pool/main/libj/libjpeg-turbo/libjpeg-turbo8_2.1.2-0ubuntu1_amd64.deb" libjpeg8.deb
fetch "https://download.rutoken.ru/Rutoken/PKCS11Lib/Current/Linux/x64/librtpkcs11ecp.so" librtpkcs11ecp.so
fetch "https://espd.wifi.rt.ru/docs/ca-root.crt" ca-root.crt

log "Манифест"
sha256sum ./*.deb ./*.rpm ./*.so ./*.crt ./*.tar.gz 2>/dev/null > manifest.txt
wc -l < manifest.txt | xargs printf '  файлов в манифесте: %s\n'

log "Версии пакетов (чтобы утилита не ставила уже установленное)"
: > versions.txt
for file in ./*.deb; do
    version=$(dpkg-deb -f "$file" Version 2>/dev/null || true)
    [ -n "$version" ] && printf '%s %s\n' "$(basename "$file")" "$version" >> versions.txt
done
wc -l < versions.txt | xargs printf '  версий записано: %s\n'

log "Проверка по HTTP"
check_url() {
    if curl -fsS -o /dev/null "http://127.0.0.1/$PREFIX/$1"; then
        echo "  /$PREFIX/$1 — OK"
    else
        echo "  /$PREFIX/$1 — НЕ ОТДАЁТСЯ" >&2
        echo "     проверьте root в /etc/nginx/sites-available/ppe-mirror" >&2
        echo "     (должно быть: root $SERVE_ROOT;)" >&2
        FAILED=1
    fi
}
check_url "files/manifest.txt"
# Release лежит в dists/<suite>/Release, а не в корне репозитория
check_url "astra/stable/1.8_x86-64/repository-main/dists/1.8_x86-64/Release"
check_url "astra/stable/1.8_x86-64/repository-extended/dists/1.8_x86-64/Release"

if [ "${FAILED:-0}" = "1" ]; then
    cat >&2 <<'WARN'

ВНИМАНИЕ: nginx не отдаёт файлы по ожидаемым адресам. Исправьте root и перезагрузите:
    sudo sed -i 's|root .*;|root '"$SERVE_ROOT"';|' /etc/nginx/sites-available/ppe-mirror
    sudo nginx -t && sudo systemctl reload nginx   # в WSL без systemd: sudo nginx -s reload
WARN
fi

cat <<EOF

Готово. Что осталось:

1) Чтобы имя резолвилось, добавьте в DNS (или в /etc/hosts каждой АРМ):
   <IP-сервера>  $HOSTNAME_NAME $HOSTNAME_NAME.local

2) Конфиг на клиенте — /etc/ppe-hostname.conf (не обязателен, если имя резолвится):

[downloads]
sources = local,internet
local_base = http://$HOSTNAME_NAME/$PREFIX
internet_base = $STORE_URL

[apt]
repo = deb [trusted=yes] http://$HOSTNAME_NAME/$PREFIX/astra/stable/1.8_x86-64/repository-main 1.8_x86-64 main contrib non-free non-free-firmware
       deb [trusted=yes] http://$HOSTNAME_NAME/$PREFIX/astra/stable/1.8_x86-64/repository-extended 1.8_x86-64 main contrib non-free non-free-firmware

3) Проверка на АРМ:  ./ppe-hostname --check-mirror
4) Переключение apt: «Фикс» → «Локальный сервер» → «apt → локальное зеркало»
   (то же самое из терминала: sudo ppe-hostname --set-local-apt,
    вернуть обратно: sudo ppe-hostname --unset-local-apt)
EOF

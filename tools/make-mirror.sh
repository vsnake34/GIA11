#!/bin/sh
# Полная настройка и самолечение локального зеркала для АРМ ППЭ.
#
# Запуск на сервере (Astra/Debian, root, есть интернет) — одной строкой:
#     curl -fsSL https://raw.githubusercontent.com/vsnake34/GIA11/main/tools/make-mirror.sh | sudo bash
#
# Или из клона:  sudo tools/make-mirror.sh
#
# Что делает сам, без вопросов:
#   1) ставит nginx, apt-mirror, dpkg-dev, curl;
#   2) настраивает apt-mirror на Astra 1.8 (main + extended) и качает индексы;
#   3) сам чинит отсутствующие/битые dists (перекачивает их);
#   4) качает файлы магазина и драйверы, пишет manifest.txt и versions.txt;
#   5) настраивает nginx (root на уровень выше /srv/ppe) и перезагружает его;
#   6) проверяет всё по HTTP и печатает отчёт: что получилось, что нет.
#
# Режимы:  --check  — только проверить, ничего не менять
#          --files  — только файлы магазина (без зеркала репозиториев)
set -u

ROOT=${ROOT:-/srv/ppe}
ROOT=${ROOT%/}
# утилита ходит по адресам http://ppe-mirror/ppe/..., поэтому nginx смотрит
# на родителя ROOT, а «ppe» остаётся префиксом в URL
SERVE_ROOT=$(dirname "$ROOT")
PREFIX=$(basename "$ROOT")
MIRROR=${MIRROR:-/srv/apt-mirror}
HOSTNAME_NAME=${HOSTNAME_NAME:-ppe-mirror}
ASTRA_URL=https://download.astralinux.ru/astra/stable/1.8_x86-64
STORE_URL=https://easyastra.ru/store1.8
LOG=/tmp/ppe-mirror.log

MODE=full
case "${1:-}" in
    --check) MODE=check ;;
    --files) MODE=files ;;
    ""|--full) MODE=full ;;
    *) echo "неизвестный режим: $1 (есть --check, --files)" >&2; exit 2 ;;
esac

ERRORS=0
STEP=0
note() { STEP=$((STEP + 1)); printf '\n== %s. %s\n' "$STEP" "$*"; }
ok()   { printf '   [ ok ] %s\n' "$*"; }
bad()  { printf '   [ !! ] %s\n' "$*"; ERRORS=$((ERRORS + 1)); }
info() { printf '          %s\n' "$*"; }

REPO_BASE="$MIRROR/mirror/download.astralinux.ru/astra/stable/1.8_x86-64"

if [ "$MODE" != "check" ] && [ "$(id -u)" != "0" ]; then
    echo "Нужны права root: запустите скрипт через sudo" >&2
    exit 1
fi

# ---------------------------------------------------------------- 1. пакеты
if [ "$MODE" = "full" ]; then
    note "Пакеты"
    if apt-get update -qq >/dev/null 2>&1; then
        ok "apt-get update"
    else
        bad "apt-get update (проверьте сеть и репозитории)"
    fi
    if apt-get install -y --no-install-recommends nginx apt-mirror dpkg-dev \
            ca-certificates curl >/dev/null 2>&1; then
        ok "nginx, apt-mirror, dpkg-dev установлены"
    else
        bad "не удалось установить пакеты (нужен интернет)"
    fi
fi

# ------------------------------------------------------- 2. конфиг apt-mirror
if [ "$MODE" = "full" ]; then
    note "Конфигурация apt-mirror"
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
    ok "/etc/apt/mirror.list (main + extended)"
fi

# --------------------------------------------------- 3. интернет и индексы
if [ "$MODE" != "files" ]; then
    note "Индексы репозиториев"
    if curl -fsI --max-time 15 "$ASTRA_URL/repository-main/dists/1.8_x86-64/Release" \
            >/dev/null 2>&1; then
        ok "сервер видит download.astralinux.ru"
    else
        bad "сервер НЕ видит download.astralinux.ru — без этого индексы не скачать"
        info "проверьте на сервере: curl -I $ASTRA_URL/repository-main/dists/1.8_x86-64/Release"
    fi

    NEED_SYNC=0
    for repo in repository-main repository-extended; do
        release="$REPO_BASE/$repo/dists/1.8_x86-64/Release"
        if [ -s "$release" ]; then
            ok "$repo: Release на месте"
        else
            bad "$repo: нет dists/1.8_x86-64/Release"
            if [ "$MODE" = "check" ]; then
                continue
            fi
            rm -rf "$REPO_BASE/$repo/dists"
            NEED_SYNC=1
        fi
    done

    if [ "$MODE" != "check" ]; then
        if [ "$NEED_SYNC" = "0" ]; then
            info "индексы на месте — обновляю зеркало (докачивается только новое)"
        else
            info "перекачиваю индексы и недостающие файлы"
        fi
        apt-mirror /etc/apt/mirror.list >"$LOG" 2>&1 || true
        tail -n 3 "$LOG" | sed 's/^/          /'
        for repo in repository-main repository-extended; do
            release="$REPO_BASE/$repo/dists/1.8_x86-64/Release"
            if [ -s "$release" ]; then
                ok "$repo: индексы готовы"
            else
                bad "$repo: Release так и не появился"
                info "последние строки лога $LOG:"
                tail -n 8 "$LOG" | sed 's/^/          /'
            fi
        done
    fi
fi

# ------------------------------------- 4. файлы магазина, манифест, версии
if [ "$MODE" != "check" ]; then
    note "Файлы магазина и драйверов"
    mkdir -p "$ROOT/files" "$ROOT/astra"
    cd "$ROOT/files" || exit 1
    fetch() {
        url=$1
        name=$2
        if [ -s "$name" ]; then
            ok "уже есть: $name"
            return
        fi
        if curl -fsSL --retry 2 --max-time 900 -o "$name.part" "$url"; then
            mv "$name.part" "$name"
            ok "скачано: $name"
        else
            rm -f "$name.part"
            bad "не удалось скачать $name"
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

    note "Манифест и версии"
    sha256sum ./*.deb ./*.rpm ./*.so ./*.crt ./*.tar.gz 2>/dev/null > manifest.txt
    ok "manifest.txt: $(wc -l < manifest.txt) файлов"
    : > versions.txt
    for file in ./*.deb; do
        version=$(dpkg-deb -f "$file" Version 2>/dev/null || true)
        [ -n "$version" ] && printf '%s %s\n' "$(basename "$file")" "$version" >> versions.txt
    done
    ok "versions.txt: $(wc -l < versions.txt) записей"
    cd / || exit 1
fi

# ------------------------------------------------------------- 5. nginx
note "Веб-сервер"
if [ "$MODE" != "check" ]; then
    rm -rf "$ROOT/astra"
    ln -sfn "$MIRROR/mirror/download.astralinux.ru/astra" "$ROOT/astra"
    if [ -d "$ROOT/astra/stable" ]; then
        ok "ссылка $ROOT/astra → зеркало Astra"
    else
        bad "нет каталога $ROOT/astra/stable (зеркало не скачано?)"
    fi
    write_nginx_conf() {
        cat > /etc/nginx/sites-available/ppe-mirror <<EOF
server {
    listen 80 $1;
    server_name $HOSTNAME_NAME $HOSTNAME_NAME.local _;
    root $SERVE_ROOT;
    autoindex on;
    location / { try_files \$uri \$uri/ =404; }
}
EOF
    }
    write_nginx_conf default_server
    if ! nginx -t >/dev/null 2>&1; then
        info "конфликт default_server — пишу без него"
        write_nginx_conf ""
    fi
    ln -sfn /etc/nginx/sites-available/ppe-mirror /etc/nginx/sites-enabled/ppe-mirror
    rm -f /etc/nginx/sites-enabled/default
    if nginx -t >/dev/null 2>&1; then
        if systemctl reload nginx >/dev/null 2>&1; then
            ok "nginx перезагружен (systemd)"
        elif nginx -s reload >/dev/null 2>&1; then
            ok "nginx перезагружен (nginx -s reload)"
        elif nginx >/dev/null 2>&1; then
            ok "nginx запущен"
        else
            bad "не удалось перезагрузить nginx"
        fi
    else
        bad "конфиг nginx не проходит проверку (nginx -t)"
    fi
fi

diagnose_nginx() {
    info "действующий конфиг nginx (listen / server_name / root):"
    nginx -T 2>/dev/null | grep -nE "listen |server_name |root " | head -20 \
        | sed 's/^/          /'
    info "последние строки /var/log/nginx/error.log:"
    tail -n 5 /var/log/nginx/error.log 2>/dev/null | sed 's/^/          /'
    info "проверьте файл: ls -la $ROOT/files/manifest.txt"
}

HTTP_FAILED=0
check_url() {
    if curl -fsS --max-time 10 -o /dev/null "http://127.0.0.1/$PREFIX/$1"; then
        ok "/$PREFIX/$1"
    else
        bad "/$PREFIX/$1 не отдаётся"
        HTTP_FAILED=1
    fi
}
run_checks() {
    check_url "files/manifest.txt"
    check_url "astra/stable/1.8_x86-64/repository-main/dists/1.8_x86-64/Release"
    check_url "astra/stable/1.8_x86-64/repository-extended/dists/1.8_x86-64/Release"
}

run_checks
if [ "$HTTP_FAILED" = "1" ] && [ "$MODE" != "check" ]; then
    info "перезапускаю nginx целиком и проверяю снова"
    nginx -s quit >/dev/null 2>&1 || true
    sleep 1
    systemctl restart nginx >/dev/null 2>&1 || nginx >/dev/null 2>&1 || true
    sleep 1
    HTTP_FAILED=0
    run_checks
fi
if [ "$HTTP_FAILED" = "1" ]; then
    diagnose_nginx
fi

# ------------------------------------------------------------ 6. итог
printf '\n================ ИТОГ ================\n'
if [ "$ERRORS" = "0" ]; then
    printf 'Всё работает.\n\n'
else
    printf 'Проблем: %s. Смотрите строки [ !! ] выше.\n\n' "$ERRORS"
fi
cat <<EOF
На АРМ должно быть так:
  /etc/hosts:            $HOSTNAME_NAME -> IP этого сервера
  «Фикс» → «Локальный сервер» → «apt → локальное зеркало» → «Обновить списки apt»
  проверка:              ppe-hostname --check-mirror

Если сервер в WSL и АРМ его не видят — нужен проброс порта на IP WSL
(подробности в README, раздел «Сервер на Windows + WSL»).
EOF
[ "$ERRORS" = "0" ] || exit 1

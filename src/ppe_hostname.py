#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""АРМ ППЭ: настройка рабочего места (hostname, IP, прокси, сертификат).

Один исполняемый ELF-файл (см. launcher.c / build.sh): внутри — этот
Python-код. Приложение с вкладками:
  * Имя ПК     — уникальный hostname и запись в /etc/hosts;
  * Сеть (IP)  — статический адрес/шлюз/DNS 95.167.167.95, .96 и MTU 1500;
  * Прокси     — 10.0.<код региона>.52:3128, системные настройки и /etc/environment;
  * Сертификат — корневой сертификат ЕСПД: системное хранилище + NSS (Chromium/Firefox).

Все привилегированные действия выполняются через pkexec (резерв — sudo + zenity),
терминал не требуется.
"""

import atexit
import configparser
import glob
import importlib
import io
import json
import select
import ipaddress
import os
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request

try:
    from driver_blobs import *  # noqa: F401,F403
except Exception:  # noqa: BLE001 - во встроенном варианте константы уже определены
    pass
import webbrowser


# Временный файл исходника, созданный ELF-лаунчером: удаляем после запуска
try:
    _temp_source = os.environ.get("PPE_TEMP")
    if _temp_source:
        os.unlink(_temp_source)
except OSError:
    pass


APP_TITLE = "Настройка АРМ ППЭ"
DEFAULT_HOSTS = "/etc/hosts"
INSTALLED_HELPER = "/usr/local/bin/ppe-hostname"
DESKTOP_PATH = "/usr/share/applications/ppe-hostname.desktop"
NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")

# apt с зависимостями (fpc, openjdk, pycharm, кодеки) качается и ставится
# минутами: стандартных 120 секунд не хватало, и установка обрывалась
# «по таймауту», хотя пакет уже качался.
APT_TIMEOUT = 1800

# ------------------------------------------------------------ локальное зеркало
# Если в сети резолвится ppe-mirror (или адрес задан в /etc/ppe-hostname.conf),
# файлы качаются с локального сервера; иначе — из интернета.
CONFIG_PATH = "/etc/ppe-hostname.conf"
LOCAL_APT_PATH = "/etc/apt/sources.list.d/ppe-local.list"
DEFAULT_MIRROR_HOSTS = ("ppe-mirror", "ppe-mirror.local")
MIRROR_FILES_SUBDIR = "/files"
DEFAULT_INTERNET_BASE = "https://easyastra.ru"
MIRROR_PROBE_FILE = "manifest.txt"
CERT_URL = "https://espd.wifi.rt.ru/docs/ca-root.crt"
PANTUM_URL = ("https://www.prink.it/images/FILES/IT/driver/"
              "Pantum-M6200-M6500-M6550-M6600-MS6000-Series-LINUX-Driver-V1-4-0-tar.gz")
PANAKVS_URL = ("http://bugs.rosalinux.ru/rosa/repo-archive/rosa13/rosa13/"
               "x86_64/non-free/libsane-panakvs-1.7.0-2-rosa13.x86_64.rpm")
RUTOKEN_URL = ("https://download.rutoken.ru/Rutoken/PKCS11Lib/Current/Linux/x64/librtpkcs11ecp.so")
DEVCPP_URL = "https://easyastra.ru/store1.8/devcpp.deb"
FOXIT_URL = "https://easyastra.ru/store1.8/foxitreader.deb"
# Этих пакетов нет в репозиториях Astra — они лежат в магазине easyastra.ru
CODEBLOCKS_URL = "https://easyastra.ru/store1.8/codeblocks.deb"
PYCHARM_URL = "https://easyastra.ru/store1.8/pycharm.deb"
R7OFFICE_URL = "https://easyastra.ru/store1.8/r7-office.deb"
LIBJPEG_URL = ("http://archive.ubuntu.com/ubuntu/pool/main/libj/"
               "libjpeg-turbo/libjpeg-turbo8_2.1.2-0ubuntu1_amd64.deb")

# Корневой сертификат ЕСПД (ca-root.crt), встроен на случай отсутствия сети
CERT_B64 = """LS0tLS1CRUdJTiBDRVJUSUZJQ0FURS0tLS0tCk1JSUN3VENDQWlLZ0F3SUJBZ0lKQUkzTWwxMTdu
L1g2TUFvR0NDcUdTTTQ5QkFNRE1Ia3hDekFKQmdOVkJBWVQKQWxKVk1Sd3dHZ1lEVlFRSURCTTNP
Q0JUWVdsdWRDQlFaWFJsY25OaWRYSm5NUTh3RFFZRFZRUUhEQVpOYjNOagpiM2N4R2pBWUJnTlZC
QW9NRVZCS1UwTWdJbEp2YzNSbGJHVmpiMjBpTVI4d0hRWURWUVFEREJaRFFTQlNiMjkwCklGTnZZ
MmxoYkNCUFltcGxZM1J6TUI0WERURTVNVEV3TmpBeE5UQTBOVm9YRFRJNU1URXdNekF4TlRBME5W
b3cKZVRFTE1Ba0dBMVVFQmhNQ1VsVXhIREFhQmdOVkJBZ01FemM0SUZOaGFXNTBJRkJsZEdWeWMy
SjFjbWN4RHpBTgpCZ05WQkFjTUJrMXZjMk52ZHpFYU1CZ0dBMVVFQ2d3UlVFcFRReUFpVW05emRH
VnNaV052YlNJeEh6QWRCZ05WCkJBTU1Ga05CSUZKdmIzUWdVMjlqYVdGc0lFOWlhbVZqZEhNd2da
c3dFQVlIS29aSXpqMENBUVlGSzRFRUFDTUQKZ1lZQUJBRWJLeG9DdVpQcE1tQUZOSUUzTGovcjN6
aHozdU53cm9CMlozYWJFS1BJeE9yMDM0cWsydmlQNkdTNgpkR0s3ZVBPNXFnQmpCZ1VZOHZZR1Vq
cHZxR2FENmdEMTI2RkFzRWExUHhuVm8rTlczVW80aWl4V09SYmtoOStlCkpURHY5TnRjSVYxeUc3
d3NMWFZRSjBsOXhUb1R6WlRtd0o0VDdUb0pwU0RvY2thdEc5Y0pwS05RTUU0d0hRWUQKVlIwT0JC
WUVGTENGRC9ERk1hem1pY0VQT2JsR20zaXpXR3hCTUI4R0ExVWRJd1FZTUJhQUZMQ0ZEL0RGTWF6
bQppY0VQT2JsR20zaXpXR3hCTUF3R0ExVWRFd1FGTUFNQkFmOHdDZ1lJS29aSXpqMEVBd01EZ1l3
QU1JR0lBa0lCCkxGcThkbm1xdkJRbDdkTSsrV21seERPNlZ0bmM2MDJWdHNSc1ZmSTZ3WUpkeTlv
MzRhamt4cjAyZkZxWXNtVWgKTi8wSFlJVUprYmwvM1ArL2RmbGUraDhDUWdFOE1DRE9GUG53Y09R
SHR4Ly9hT0FEdjRrdjNpZDdwTDMya09JSgpERnhWbEhhU3dkRUhiOVpEM3piVGpsYUpkaU9FdDBm
VzViSDI0cHNtcUs1YVlzU092UT09Ci0tLS0tRU5EIENFUlRJRklDQVRFLS0tLS0K"""
DNS_DEFAULT = "95.167.167.95, 95.167.167.96"
BYPASS_DEFAULT = ("localhost,127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,"
                  "192.168.0.0/16,*.local")
HINT = ("Имя должно быть уникальным на всю экзаменационную сеть: латинские "
        "строчные буквы, цифры и дефис, например ppe77-01.")

DESKTOP_ENTRY = """[Desktop Entry]
Type=Application
Name=Настройка АРМ ППЭ
Comment=Имя ПК, статический IP, прокси и сертификат ЕСПД
Exec=/usr/local/bin/ppe-hostname
Icon=preferences-system
Terminal=false
Categories=System;Settings;
Keywords=hostname;ip;proxy;сертификат;ППЭ;
"""

REGIONS = [
    (1, "Республика Адыгея"), (2, "Республика Башкортостан"),
    (3, "Республика Бурятия"), (4, "Республика Алтай"),
    (5, "Республика Дагестан"), (6, "Республика Ингушетия"),
    (7, "Кабардино-Балкарская Республика"), (8, "Республика Калмыкия"),
    (9, "Карачаево-Черкесская Республика"), (10, "Республика Карелия"),
    (11, "Республика Коми"), (12, "Республика Марий Эл"),
    (13, "Республика Мордовия"), (14, "Республика Саха (Якутия)"),
    (15, "Республика Северная Осетия — Алания"), (16, "Республика Татарстан"),
    (17, "Республика Тыва"), (18, "Удмуртская Республика"),
    (19, "Республика Хакасия"), (21, "Чувашская Республика"),
    (22, "Алтайский край"), (23, "Краснодарский край"),
    (24, "Красноярский край"), (25, "Приморский край"),
    (26, "Ставропольский край"), (27, "Хабаровский край"),
    (28, "Амурская область"), (29, "Архангельская область"),
    (30, "Астраханская область"), (31, "Белгородская область"),
    (32, "Брянская область"), (33, "Владимирская область"),
    (34, "Волгоградская область"), (35, "Вологодская область"),
    (36, "Воронежская область"), (37, "Ивановская область"),
    (38, "Иркутская область"), (39, "Калининградская область"),
    (40, "Калужская область"), (41, "Камчатский край"),
    (42, "Кемеровская область"), (43, "Кировская область"),
    (44, "Костромская область"), (45, "Курганская область"),
    (46, "Курская область"), (47, "Ленинградская область"),
    (48, "Липецкая область"), (49, "Магаданская область"),
    (50, "Московская область"), (51, "Мурманская область"),
    (52, "Нижегородская область"), (53, "Новгородская область"),
    (54, "Новосибирская область"), (55, "Омская область"),
    (56, "Оренбургская область"), (57, "Орловская область"),
    (58, "Пензенская область"), (59, "Пермский край"),
    (60, "Псковская область"), (61, "Ростовская область"),
    (62, "Рязанская область"), (63, "Самарская область"),
    (64, "Саратовская область"), (65, "Сахалинская область"),
    (66, "Свердловская область"), (67, "Смоленская область"),
    (68, "Тамбовская область"), (69, "Тверская область"),
    (70, "Томская область"), (71, "Тульская область"),
    (72, "Тюменская область"), (73, "Ульяновская область"),
    (74, "Челябинская область"), (75, "Забайкальский край"),
    (76, "Ярославская область"), (77, "г. Москва"),
    (78, "г. Санкт-Петербург"), (79, "Еврейская автономная область"),
    (80, "Донецкая Народная Республика"), (81, "Луганская Народная Республика"),
    (82, "Республика Крым"), (83, "Ненецкий автономный округ"),
    (84, "Херсонская область"), (85, "Запорожская область"),
    (86, "Ханты-Мансийский автономный округ — Югра"),
    (87, "Чукотский автономный округ"),
    (89, "Ямало-Ненецкий автономный округ"), (92, "г. Севастополь"),
    (95, "Чеченская Республика"),
]


def run(cmd, **kwargs):
    kwargs.setdefault("stdin", subprocess.DEVNULL)
    kwargs.setdefault("timeout", 120)
    return subprocess.run(cmd, capture_output=True, text=True, **kwargs)


def _first_available(names):
    """Первая найденная в PATH программа из списка (или None)."""
    for name in names:
        if shutil.which(name):
            return name
    return None


def _spawn(cmd, timeout=None, env=None):
    """Запуск внешней программы без исключений: диалог может не открыться."""
    try:
        return subprocess.run(cmd, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=timeout,
                              env=env)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None



# ------------------------------------------------------------ локальное зеркало

HOSTS_BEGIN = "# >>> АРМ ППЭ: локальное зеркало (создано утилитой)"
HOSTS_END = "# <<< АРМ ППЭ: локальное зеркало"
MIRROR_HOSTNAMES = ("ppe-mirror", "ppe-mirror.local")


def read_hosts(hosts_path=None):
    path = hosts_path or DEFAULT_HOSTS
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


def strip_mirror_hosts(content):
    """Убрать прежние записи ppe-mirror и наш блок, не трогая остальные строки."""
    result = []
    inside = False
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith(HOSTS_BEGIN):
            inside = True
            continue
        if inside:
            if stripped.startswith(HOSTS_END):
                inside = False
            continue
        if not stripped or stripped.startswith("#"):
            result.append(line)
            continue
        parts = stripped.split()
        names = parts[1:]
        if any(name in MIRROR_HOSTNAMES for name in names):
            kept = [name for name in names if name not in MIRROR_HOSTNAMES]
            if kept:
                result.append(parts[0] + "\t" + " ".join(kept))
            continue
        result.append(line)
    return "\n".join(result)


def mirror_host_entry(hosts_path=None):
    """IP, прописанный для ppe-mirror в hosts (или пустая строка)."""
    for line in read_hosts(hosts_path).splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        parts = stripped.split()
        if len(parts) >= 2 and any(name in MIRROR_HOSTNAMES for name in parts[1:]):
            return parts[0]
    return ""


def set_mirror_host(address, hosts_path=None):
    """Прописать ppe-mirror → address в /etc/hosts (с резервной копией)."""
    path = hosts_path or DEFAULT_HOSTS
    address = (address or "").strip()
    try:
        ipaddress.ip_address(address)
    except ValueError:
        raise RuntimeError("«%s» не похоже на IP-адрес. Пример: 10.0.5.10" % address)
    if os.path.exists(path):
        try:
            shutil.copy2(path, path + ".bak-ppe")
        except OSError:
            pass
    base = strip_mirror_hosts(read_hosts(path)).rstrip("\n")
    block = "%s\n%s\t%s\n%s\n" % (HOSTS_BEGIN, address,
                                     " ".join(MIRROR_HOSTNAMES), HOSTS_END)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write((base + "\n" if base else "") + block)
    os.chmod(path, 0o644)
    return address


def clear_mirror_host(hosts_path=None):
    """Убрать запись ppe-mirror из /etc/hosts."""
    path = hosts_path or DEFAULT_HOSTS
    # читаем ДО открытия на запись: open(..., "w") обнуляет файл
    content = strip_mirror_hosts(read_hosts(path)).rstrip("\n")
    if os.path.exists(path):
        try:
            shutil.copy2(path, path + ".bak-ppe")
        except OSError:
            pass
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(content + "\n")
    os.chmod(path, 0o644)
    return True


def load_settings():
    """Настройки зеркала: /etc/ppe-hostname.conf, ~/.config/… и переменные окружения."""
    values = {
        "sources": "auto",
        "local_base": "",
        "internet_base": DEFAULT_INTERNET_BASE,
        "local_timeout": "6",
        "mirror_hosts": ",".join(DEFAULT_MIRROR_HOSTS),
        "apt_repo": "",
    }
    parser = configparser.ConfigParser()
    try:
        parser.read([os.path.expanduser("~/.config/ppe-hostname.conf"), CONFIG_PATH])
    except (OSError, configparser.Error):
        parser = None
    if parser is not None:
        pairs = (("downloads", "sources", "sources"),
                 ("downloads", "local_base", "local_base"),
                 ("downloads", "internet_base", "internet_base"),
                 ("downloads", "local_timeout", "local_timeout"),
                 ("downloads", "mirror_hosts", "mirror_hosts"),
                 ("apt", "repo", "apt_repo"))
        for section, option, key in pairs:
            try:
                if parser.has_option(section, option):
                    values[key] = parser.get(section, option).strip()
            except configparser.Error:
                continue
    env = os.environ
    if env.get("PPE_MIRROR"):
        values["local_base"] = env["PPE_MIRROR"]
        if values["sources"] == "auto":
            values["sources"] = "local,internet"
    if env.get("PPE_INTERNET"):
        values["internet_base"] = env["PPE_INTERNET"]
    if env.get("PPE_SOURCES"):
        values["sources"] = env["PPE_SOURCES"]
    return values


def source_order(value):
    """Порядок источников: ['local', 'internet'] по умолчанию."""
    value = (value or "auto").strip().lower()
    if value in ("", "auto"):
        return ["local", "internet"]
    items = [item.strip() for item in value.replace(";", ",").split(",") if item.strip()]
    order = [item for item in items if item in ("local", "internet")]
    return order or ["local", "internet"]


def discover_mirror(hosts=None):
    """Имя локального сервера, которое резолвится в сети (ppe-mirror)."""
    if hosts is None:
        hosts = load_settings()["mirror_hosts"]
    for name in [item.strip() for item in str(hosts).split(",") if item.strip()]:
        try:
            socket.getaddrinfo(name, None, proto=socket.IPPROTO_TCP)
        except OSError:
            continue
        return name
    return None


def local_mirror_bases(settings=None):
    """Базовые адреса локального зеркала (файлы лежат в <base>/files)."""
    settings = settings or load_settings()
    bases = [item.strip().rstrip("/")
             for item in settings["local_base"].split(",") if item.strip()]
    if bases:
        return bases
    host = discover_mirror(settings["mirror_hosts"])
    if host:
        return ["http://%s/ppe" % host]
    return []


def local_apt_lines(settings=None):
    """Строки deb для локального репозитория Astra (полное зеркало)."""
    settings = settings or load_settings()
    lines = [line.strip() for line in settings["apt_repo"].splitlines()
             if line.strip().startswith("deb ")]
    if lines:
        return lines
    bases = local_mirror_bases(settings)
    if not bases:
        return []
    base = bases[0] + "/astra"
    return [
        "deb [trusted=yes] %s/stable/1.8_x86-64/repository-main "
        "1.8_x86-64 main contrib non-free non-free-firmware" % base,
        "deb [trusted=yes] %s/stable/1.8_x86-64/repository-extended "
        "1.8_x86-64 main contrib non-free non-free-firmware" % base,
    ]


def download_artifact(url, destination, timeout=900, filename=None):
    """Скачать файл: сначала с локального зеркала, при неудаче — по исходному адресу."""
    name = (filename or os.path.basename(urllib.parse.urlparse(url).path)
            or "artifact")
    settings = load_settings()
    order = source_order(settings["sources"])
    try:
        local_timeout = max(5.0, float(settings["local_timeout"]))
    except (TypeError, ValueError):
        local_timeout = 6.0

    attempts = []
    if "local" in order:
        for base in local_mirror_bases(settings):
            attempts.append((base + MIRROR_FILES_SUBDIR + "/"
                             + urllib.parse.quote(name),
                             "локальный сервер", local_timeout))
    if "internet" in order or not attempts:
        attempts.append((url, "интернет", timeout))
    if not attempts:
        raise RuntimeError("загрузка отключена настройкой sources = %s"
                           % settings["sources"])

    errors = []
    for candidate, label, limit in attempts:
        try:
            download_file(candidate, destination, timeout=limit)
            return label
        except Exception as error:  # noqa: BLE001
            errors.append("%s (%s): %s" % (candidate, label, error))
            try:
                if os.path.exists(destination):
                    os.unlink(destination)
            except OSError:
                pass
    raise RuntimeError("не удалось скачать «%s»:\n%s"
                       % (name, "\n".join(errors[-3:])))


def mirror_status(probe=False):
    """Что известно про зеркало: для вкладки «Фикс» и --check-mirror."""
    settings = load_settings()
    bases = local_mirror_bases(settings)
    host = discover_mirror(settings["mirror_hosts"])
    apt = local_apt_lines(settings)
    active = os.path.exists(LOCAL_APT_PATH)
    lines = [
        "настройки: " + CONFIG_PATH,
        "порядок источников: " + ", ".join(source_order(settings["sources"])),
        "локальный сервер: " + (", ".join(bases) if bases else "не найден"),
        "имя в сети: " + (host or "не резолвится (%s)" % settings["mirror_hosts"]),
        "hosts: " + ("ppe-mirror → " + mirror_host_entry()
                     if mirror_host_entry() else "запись ppe-mirror не настроена"),
        "интернет: " + settings["internet_base"],
        "apt-репозиторий: " + (apt[0] if apt else "не настроен"),
        "apt сейчас: " + ("локальное зеркало (%s)" % LOCAL_APT_PATH if active
                          else "интернет-репозитории (локальный файл не создан)"),
        "интернет-репозитории: " +
        ("отключены, работаем от зеркала"
         if os.path.exists(APT_SOURCES_BACKUP) else "включены"),
    ]
    if probe:
        if not bases:
            lines.append("проверка зеркала: нечего проверять")
        else:
            url = bases[0] + MIRROR_FILES_SUBDIR + "/" + MIRROR_PROBE_FILE
            try:
                with urllib.request.urlopen(url, timeout=8) as response:
                    data = response.read(65536).decode("utf-8", "replace")
                count = len([line for line in data.splitlines() if line.strip()])
                lines.append("проверка зеркала: OK, файлов в манифесте: %d" % count)
            except urllib.error.HTTPError as error:
                if error.code == 404:
                    lines.append("проверка зеркала: 404 — сервер не отдаёт файлы по "
                                 "адресу %s\n  проверьте root nginx: файлы должны "
                                 "лежать по пути /ppe/…" % url)
                else:
                    lines.append("проверка зеркала: ошибка HTTP %s" % error.code)
            except Exception as error:  # noqa: BLE001
                lines.append("проверка зеркала: ошибка (%s)" % error)
        for line in apt:
            parts = line.split()
            uri = next((part for part in parts if part.startswith("http")), "")
            if not uri:
                continue
            # в строке deb после URI идёт suite (например, 1.8_x86-64),
            # а Release лежит в <uri>/dists/<suite>/Release
            position = parts.index(uri) if uri in parts else -1
            suite = (parts[position + 1]
                     if 0 <= position < len(parts) - 1 else "")
            uri = uri.rstrip("/")
            label = ("extended" if uri.endswith("extended")
                     else "main" if uri.endswith("main") else uri)
            release_url = (uri + "/dists/" + suite + "/Release" if suite
                           else uri + "/Release")
            hint = ""
            try:
                with urllib.request.urlopen(release_url, timeout=8) as response:
                    ok = response.status == 200
                    response.read(64)
            except urllib.error.HTTPError as error:
                ok = False
                if error.code == 404:
                    hint = " (404: файлы не по этому пути — проверьте root nginx)"
            except Exception:  # noqa: BLE001
                ok = False
            if ok and suite:
                # Release есть — теперь проверяем индекс пакетов: без него
                # apt просто не видит содержимое репозитория.
                index_url = "%s/dists/%s/main/binary-amd64/Packages.gz" % (uri, suite)
                try:
                    with urllib.request.urlopen(index_url, timeout=8) as response:
                        has_index = response.status == 200
                        response.read(64)
                except Exception:  # noqa: BLE001
                    has_index = False
                if not has_index:
                    lines.append("репозиторий %s: индекс пакетов НЕ скачан "
                                 "(Release есть, Packages.gz отсутствует — "
                                 "apt-mirror не завершён)" % label)
                    continue
            lines.append("репозиторий %s: %s%s"
                         % (label, "OK" if ok else "НЕ ОТВЕЧАЕТ", hint))
    return "\n".join(lines)


APT_SOURCES_BACKUP = "/etc/apt/sources.list.bak-mirror"


def _disable_internet_sources(path=None):
    """Закомментировать интернет-репозитории Astra, пока работаем от зеркала.

    Иначе apt при равном приоритете берёт первый источник — интернет, — и в
    офлайн-сети висит на таймаутах, так и не скачав пакет с зеркала.
    """
    path = path or APT_SOURCES
    try:
        with open(path, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return False
    changed = False
    result = []
    for line in lines:
        stripped = line.strip()
        if (stripped.startswith("deb ")
                and "download.astralinux.ru" in stripped):
            result.append("# " + line +
                          "   # отключено АРМ ППЭ: работаем от локального зеркала")
            changed = True
        else:
            result.append(line)
    if not changed:
        return False
    try:
        if not os.path.exists(APT_SOURCES_BACKUP):
            shutil.copy2(path, APT_SOURCES_BACKUP)
    except OSError:
        pass
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(result) + "\n")
    return True


def _restore_internet_sources(path=None):
    """Вернуть интернет-репозитории, если мы их отключали."""
    path = path or APT_SOURCES
    if not os.path.exists(APT_SOURCES_BACKUP):
        return False
    try:
        shutil.copy2(APT_SOURCES_BACKUP, path)
        os.unlink(APT_SOURCES_BACKUP)
    except OSError:
        return False
    return True


def apt_update_tail(limit=1500):
    """apt-get update и его вывод — чтобы видеть, что мешает зеркалу."""
    result = run(["apt-get", "update", "-y"],
                 env=dict(os.environ, DEBIAN_FRONTEND="noninteractive"),
                 timeout=APT_TIMEOUT)
    text = ((result.stdout or "") + (result.stderr or "")).strip()
    if result.returncode != 0:
        raise RuntimeError("apt-get update завершился ошибкой:\n" + text[-limit:])
    return text[-limit:] or "списки обновлены"


def write_local_apt_repo():
    """Переключить apt на локальный репозиторий (полное зеркало Astra)."""
    lines = local_apt_lines()
    if not lines:
        raise RuntimeError("локальное зеркало не найдено: добавьте имя ppe-mirror "
                           "в DNS или укажите [apt] repo= в " + CONFIG_PATH)
    os.makedirs(os.path.dirname(LOCAL_APT_PATH), exist_ok=True)
    with open(LOCAL_APT_PATH, "w", encoding="utf-8") as handle:
        handle.write("# Создано АРМ ППЭ: локальное зеркало Astra\n")
        handle.write("\n".join(lines) + "\n")
    os.chmod(LOCAL_APT_PATH, 0o644)
    _disable_internet_sources()
    result = run(["apt-get", "update", "-y"],
                 env=dict(os.environ, DEBIAN_FRONTEND="noninteractive"),
                 timeout=APT_TIMEOUT)
    output = ((result.stdout or "") + (result.stderr or "")).strip()
    if result.returncode != 0 or "ppe-mirror" in output and (
            "Не удалось получить" in output or "Ошб:" in output
            or "Err:" in output):
        hint = ""
        if "404" in output:
            hint = ("\n\nСервер отвечает 404: на зеркале нет файлов Release/"
                    "InRelease. Обычно это значит, что не скачан каталог dists. "
                    "На сервере выполните\n"
                    "    sudo rm -rf /srv/apt-mirror/mirror/download.astralinux.ru/"
                    "astra/stable/1.8_x86-64/repository-*/dists\n"
                    "    sudo apt-mirror /etc/apt/mirror.list\n"
                    "и проверьте\n"
                    "    curl -I http://ppe-mirror/ppe/astra/stable/1.8_x86-64/"
                    "repository-main/dists/1.8_x86-64/Release")
        raise RuntimeError("apt-get update не смог прочитать локальное зеркало "
                           "(файл %s оставлен для проверки).%s\n\n%s"
                           % (LOCAL_APT_PATH, hint, output[-900:]))
    return LOCAL_APT_PATH


def remove_local_apt_repo():
    """Вернуть apt к репозиториям из интернета."""
    _restore_internet_sources()
    if os.path.exists(LOCAL_APT_PATH):
        os.unlink(LOCAL_APT_PATH)
    run(["apt-get", "update", "-y"],
        env=dict(os.environ, DEBIAN_FRONTEND="noninteractive"), timeout=APT_TIMEOUT)
    return LOCAL_APT_PATH


def current_hostname():
    result = run(["hostname"])
    return result.stdout.strip() if result.returncode == 0 else "(неизвестно)"


def is_installed():
    return (os.path.exists(INSTALLED_HELPER) or
            os.path.exists(os.path.expanduser("~/.local/bin/ppe-hostname")))


def self_path():
    return os.environ.get("PPE_SELF") or os.path.abspath(sys.argv[0])


def _askpass():
    """Скрипт-помощник для sudo -A.

    Возвращает None, если запрос пароля показать нечем (нет zenity/kdialog/yad):
    вызывающий код в этом случае просто не пробует запуск через sudo.
    """
    tool = _first_available(("zenity", "kdialog", "yad"))
    if tool is None:
        return None
    if tool == "kdialog":
        body = ('#!/bin/sh\nexec kdialog --password '
                '"АРМ ППЭ: пароль администратора"\n')
    elif tool == "yad":
        body = ('#!/bin/sh\nexec yad --entry --hide-text '
                '--title="АРМ ППЭ" --text="Пароль администратора"\n')
    else:
        body = ('#!/bin/sh\nexec zenity --password '
                '--title="АРМ ППЭ: пароль администратора"\n')
    fd, path = tempfile.mkstemp(prefix="ppe-askpass-", suffix=".sh")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(body)
    os.chmod(path, 0o700)
    return path


def helper_target():
    """Путь к существующему helper для запуска от root."""
    if os.path.exists(INSTALLED_HELPER):
        return INSTALLED_HELPER
    return self_path()


class RootSession:
    """Один pkexec на всё время работы: дальше команды идут в root-процесс.

    Это убирает повторный ввод пароля на каждое действие: диалог polkit
    появляется один раз, при первом привилегированном шаге.
    """

    def __init__(self):
        self.process = None
        self.lock = threading.Lock()

    def close(self):
        process, self.process = self.process, None
        if process is not None:
            try:
                process.stdin.close()
            except (OSError, ValueError):
                pass
            try:
                process.wait(timeout=5)
            except (subprocess.SubprocessError, OSError):
                try:
                    process.kill()
                except OSError:
                    pass

    def _start(self):
        command = ["pkexec", self_path(), "--serve"]
        self.process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, bufsize=1)
        # Проверяем, что процессы действительно run as root (иначе pkexec
        # не смог авторизовать, и надо идти старым путём).
        if self._request({"ping": True}, timeout=120) is None:
            self.close()
            return False
        return True

    def _request(self, payload, timeout):
        process = self.process
        if process is None:
            return None
        try:
            process.stdin.write(json.dumps(payload) + "\n")
            process.stdin.flush()
        except (OSError, ValueError):
            return None
        ready, _, _ = select.select([process.stdout], [], [], timeout)
        if not ready:
            return None
        line = process.stdout.readline()
        if not line:
            return None
        try:
            data = json.loads(line)
        except ValueError:
            return None
        return data

    def run(self, args, timeout=1800):
        """Выполнить действие; None — если сессия недоступна."""
        with self.lock:
            if self.process is None and not self._start():
                return None
            data = self._request({"args": list(args)}, timeout)
            if data is None:
                self.close()
                return None
            return subprocess.CompletedProcess(
                ["ppe-hostname"] + list(args), int(data.get("code", 1)),
                str(data.get("out", "")), "")


ROOT_SESSION = RootSession()
atexit.register(ROOT_SESSION.close)



def serve_forever():
    """Режим root-хелпера: читает JSON-команды со stdin и отвечает результатом."""
    if os.geteuid() != 0:
        print("ERROR\tрежим --serve запускается только от root", file=sys.stderr)
        return 3
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except ValueError:
            print(json.dumps({"code": 1, "out": "ERROR\tнекорректный запрос"}),
                  flush=True)
            continue
        if payload.get("ping"):
            print(json.dumps({"code": 0, "out": "OK\tpong"}), flush=True)
            continue
        args = payload.get("args") or []
        if not isinstance(args, list) or not args:
            print(json.dumps({"code": 1, "out": "ERROR\tпустая команда"}),
                  flush=True)
            continue
        buffer = io.StringIO()
        original = sys.stdout
        sys.stdout = buffer
        try:
            code = helper_main([str(item) for item in args])
        except Exception as error:  # noqa: BLE001
            code = 1
            print("ERROR\t" + str(error))
        finally:
            sys.stdout = original
        print(json.dumps({"code": code, "out": buffer.getvalue()}), flush=True)
    return 0


def privileged(extra_args):
    """Выполнить helper от root: pkexec, иначе sudo + диалог пароля."""
    args = list(extra_args)
    if args and args[0] == "--install":
        target = self_path()
    else:
        target = helper_target()
    command = [target] + args

    # Сначала — долгоживущая root-сессия (один пароль на запуск утилиты).
    if not os.environ.get("PPE_NO_PERSIST"):
        session_result = ROOT_SESSION.run(args)
        if session_result is not None:
            return session_result

    pkexec_result = None
    try:
        pkexec_result = subprocess.run(["pkexec"] + command,
                                       capture_output=True, text=True)
        if pkexec_result.returncode == 126:
            return pkexec_result
        if pkexec_result.returncode not in (127, 128):
            return pkexec_result
    except FileNotFoundError:
        pkexec_result = None

    askpass = _askpass()
    if askpass is None:
        # Ни pkexec, ни графического запроса пароля: честно сообщаем об ошибке,
        # вместо падения с исключением.
        if pkexec_result is not None:
            return pkexec_result
        return subprocess.CompletedProcess(
            command, 127, "", "Не найден ни pkexec, ни sudo с диалогом пароля")
    try:
        env = dict(os.environ, SUDO_ASKPASS=askpass)
        return subprocess.run(["sudo", "-A"] + command,
                              capture_output=True, text=True, env=env)
    except FileNotFoundError:
        if pkexec_result is not None:
            return pkexec_result
        raise
    finally:
        try:
            os.unlink(askpass)
        except OSError:
            pass


# ------------------------------------------------------------------ hostname

def read_text(path):
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


def build_plan(old_name, new_name, hosts_path):
    lines = read_text(hosts_path).splitlines()
    out, changes = [], []
    have_127 = False
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            out.append(line)
            continue
        parts = stripped.split()
        address, names = parts[0], parts[1:]
        if address == "127.0.1.1":
            have_127 = True
            new_line = "127.0.1.1\t" + new_name
            if stripped != new_line:
                changes.append((line, new_line))
            out.append(new_line)
            continue
        if old_name and old_name in names:
            seen, new_names = set(), []
            for name in names:
                candidate = new_name if name == old_name else name
                if candidate not in seen:
                    seen.add(candidate)
                    new_names.append(candidate)
            new_line = address + "\t" + " ".join(new_names)
            if new_line != line:
                changes.append((line, new_line))
            out.append(new_line)
            continue
        out.append(line)
    if not have_127:
        new_line = "127.0.1.1\t" + new_name
        changes.append(("(строка отсутствует)", new_line))
        out.append(new_line)
    return "\n".join(out) + "\n", changes


def save_hosts(hosts_path, content):
    directory = os.path.dirname(os.path.abspath(hosts_path)) or "."
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".hosts-", text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        shutil.copymode(hosts_path, tmp_path)
        os.replace(tmp_path, hosts_path)
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


def apply_hostname(new_name):
    old_name = current_hostname()
    content, changes = build_plan(old_name, new_name, DEFAULT_HOSTS)
    backup = "/etc/hosts.bak-" + time.strftime("%Y%m%d-%H%M%S")
    shutil.copy2(DEFAULT_HOSTS, backup)
    save_hosts(DEFAULT_HOSTS, content)
    result = run(["hostnamectl", "set-hostname", new_name])
    if result.returncode != 0:
        fallback = run(["hostname", new_name])
        if fallback.returncode != 0:
            raise RuntimeError((result.stderr or fallback.stderr or "").strip())
    return old_name, changes, backup


# --------------------------------------------------------------------- сеть

def network_devices(types=("ethernet", "wifi")):
    result = run(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "device", "status"])
    devices = []
    for line in result.stdout.splitlines():
        parts = line.split(":")
        if len(parts) >= 3 and parts[1] in types and parts[2] != "unmanaged":
            devices.append(parts[0])
    return devices


def ethernet_devices():
    return network_devices(("ethernet",))


def wifi_devices():
    return network_devices(("wifi",))


def wifi_networks(device):
    result = run(["nmcli", "-t", "-f", "SSID,SIGNAL,SECURITY", "device", "wifi",
                  "list", "ifname", device, "--rescan", "yes"])
    best = {}
    for line in result.stdout.splitlines():
        parts = line.split(":")
        if len(parts) < 3:
            continue
        ssid, signal, security = ":".join(parts[:-2]), parts[-2], parts[-1]
        try:
            signal_value = int(signal)
        except ValueError:
            signal_value = 0
        if ssid not in best or signal_value > best[ssid][0]:
            best[ssid] = (signal_value, security)
    return sorted(((ssid, value[0], value[1]) for ssid, value in best.items()),
                  key=lambda item: -item[1])


def connection_for_device(device):
    result = run(["nmcli", "-t", "-f", "GENERAL.CONNECTION", "device", "show", device])
    for line in result.stdout.splitlines():
        if line.startswith("GENERAL.CONNECTION:"):
            return line.split(":", 1)[1].strip()
    return ""


def mask_to_prefix(mask):
    try:
        return ipaddress.IPv4Network("0.0.0.0/" + mask.strip()).prefixlen
    except ValueError:
        pass
    if mask.strip().isdigit():
        value = int(mask.strip())
        if 0 <= value <= 32:
            return value
    raise ValueError("Маска должна быть вида 255.255.255.0 или 24")


def validate_network(address, mask, gateway, dns_text):
    ip = ipaddress.IPv4Address(address.strip())
    prefix = mask_to_prefix(mask)
    network = ipaddress.IPv4Network("%s/%d" % (ip, prefix), strict=False)
    gw = ipaddress.IPv4Address(gateway.strip()) if gateway.strip() else None
    if gw is not None and gw not in network:
        raise ValueError("Шлюз %s не входит в подсеть %s" % (gw, network))
    dns = [item.strip() for item in re.split(r"[,\s]+", dns_text) if item.strip()]
    for item in dns:
        ipaddress.IPv4Address(item)
    return str(ip), prefix, (str(gw) if gw else ""), dns


def has_embedded(name):
    """Есть ли в сборке встроенный файл драйвера."""
    return bool(globals().get(name))


def network_info_text(device):
    """Текущие настройки сети для выбранного интерфейса."""
    lines = ["Устройство: %s" % device]
    state = connection = ""
    result = run(["nmcli", "-t", "-f", "GENERAL.STATE,GENERAL.CONNECTION",
                  "device", "show", device])
    for line in result.stdout.splitlines():
        if line.startswith("GENERAL.STATE:"):
            state = line.split(":", 1)[1].strip()
        elif line.startswith("GENERAL.CONNECTION:"):
            connection = line.split(":", 1)[1].strip()
    lines.append("Состояние: %s" % (state or "—"))
    lines.append("Соединение: %s" % (connection or "—"))
    profile = {}
    if connection:
        result = run(["nmcli", "-t", "-f",
                      "ipv4.method,ipv4.addresses,ipv4.gateway,ipv4.dns",
                      "connection", "show", connection])
        for line in result.stdout.splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                profile[key] = value

    live = {}
    result = run(["nmcli", "-t", "-f", "IP4.ADDRESS,IP4.GATEWAY,IP4.DNS",
                  "device", "show", device])
    for line in result.stdout.splitlines():
        key, _, value = line.partition(":")
        if key.startswith("IP4.ADDRESS"):
            live.setdefault("address", value)
        elif key == "IP4.GATEWAY":
            live["gateway"] = value
        elif key.startswith("IP4.DNS"):
            live.setdefault("dns", []).append(value)

    if connection:
        lines.append("Метод IPv4: %s" % (profile.get("ipv4.method") or "—"))
    address = live.get("address") or profile.get("ipv4.addresses") or "—"
    gateway = live.get("gateway") or profile.get("ipv4.gateway") or "—"
    dns = ", ".join(live.get("dns", [])) or profile.get("ipv4.dns") or "—"
    lines.append("Адрес: %s" % address)
    lines.append("Шлюз: %s" % gateway)
    lines.append("DNS: %s" % dns)
    mtu = ""
    try:
        mtu = read_text("/sys/class/net/%s/mtu" % device).strip()
    except OSError:
        pass
    lines.append("MTU: %s" % (mtu or "—"))
    return "\n".join(lines)


def net_commands(device, address, gw, dns, mtu):
    if isinstance(dns, str):
        dns = [item for item in re.split(r"[,\s]+", dns) if item]
    name = connection_for_device(device)
    if not name:
        raise RuntimeError("Не найдено соединение для интерфейса " + device)
    command = ["nmcli", "connection", "modify", name,
               "ipv4.method", "manual",
               "ipv4.addresses", address]
    if gw:
        command += ["ipv4.gateway", gw]
    if dns:
        # nmcli ожидает список DNS через пробел, а не через запятую
        command += ["ipv4.dns", " ".join(dns)]
    command += ["ipv4.ignore-auto-dns", "yes", "ipv6.method", "ignore"]
    if mtu:
        command += ["802-3-ethernet.mtu", str(mtu)]
    return name, [command, ["nmcli", "connection", "up", name]]


def apply_network(device, address, gw, dns, mtu):
    name, commands = net_commands(device, address, gw, dns, mtu)
    for command in commands:
        result = run(command)
        if result.returncode != 0:
            raise RuntimeError((result.stderr or result.stdout or "").strip())
    return name


def apply_dhcp(device):
    name = connection_for_device(device)
    if not name:
        raise RuntimeError("Не найдено соединение для интерфейса " + device)
    for command in (
            ["nmcli", "connection", "modify", name,
             "ipv4.method", "auto", "ipv4.addresses", "",
             "ipv4.gateway", "", "ipv4.dns", "", "ipv4.ignore-auto-dns", "no"],
            ["nmcli", "connection", "up", name]):
        result = run(command)
        if result.returncode != 0:
            raise RuntimeError((result.stderr or result.stdout or "").strip())
    return name


# ------------------------------------------------------------------- прокси

def proxy_host_for_region(code):
    return "10.0.%d.52" % int(code)


def proxy_gsettings_commands(host, port, bypass):
    items = [item.strip() for item in re.split(r"[,\s]+", bypass) if item.strip()]
    if "localhost" not in items:
        items.insert(0, "localhost")
    gvariant = "[" + ",".join("'%s'" % item.replace("'", "") for item in items) + "]"
    commands = [
        ["gsettings", "set", "org.gnome.system.proxy", "mode", "manual"],
        ["gsettings", "set", "org.gnome.system.proxy", "ignore-hosts", gvariant],
    ]
    for scheme in ("http", "https", "ftp"):
        commands += [
            ["gsettings", "set", "org.gnome.system.proxy." + scheme, "host", host],
            ["gsettings", "set", "org.gnome.system.proxy." + scheme, "port", str(port)],
        ]
    return commands


def apply_proxy_user(host, port, bypass):
    errors = []
    for command in proxy_gsettings_commands(host, port, bypass):
        result = run(command)
        if result.returncode != 0:
            errors.append((result.stderr or "").strip())
    if shutil.which("kwriteconfig5"):
        url = "http://%s:%s" % (host, port)
        for key, value in (("ProxyType", "1"), ("httpProxy", url),
                           ("httpsProxy", url), ("ftpProxy", url),
                           ("NoProxyFor", bypass)):
            run(["kwriteconfig5", "--file", "kioslaverc",
                 "--group", "Proxy Settings", "--key", key, value])
    return errors


def firefox_profiles():
    base = os.path.expanduser("~/.mozilla/firefox")
    if not os.path.isdir(base):
        return []
    return glob.glob(os.path.join(base, "*", "prefs.js"))


def apply_firefox_proxy(host, port, bypass, enabled=True):
    """Прописывает прокси в prefs.js всех профилей Firefox."""
    prefs = [("network.proxy.type", "1" if enabled else "0")]
    if enabled:
        prefs += [
            ("network.proxy.http", '"%s"' % host),
            ("network.proxy.http_port", str(int(port))),
            ("network.proxy.ssl", '"%s"' % host),
            ("network.proxy.ssl_port", str(int(port))),
            ("network.proxy.share_proxy_settings", "true"),
            ("network.proxy.no_proxies_on", '"%s"' % bypass.replace('"', "")),
        ]
    keys = {key for key, _ in prefs}
    updated = 0
    for path in firefox_profiles():
        try:
            lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
        except OSError:
            continue
        filtered = []
        for line in lines:
            match = re.match(r'\s*user_pref\("([^"]+)"', line)
            if match and match.group(1) in keys:
                continue
            filtered.append(line)
        for key, value in prefs:
            filtered.append('user_pref("%s", %s);' % (key, value))
        backup = path + ".bak-ppe"
        if not os.path.exists(backup):
            try:
                shutil.copy2(path, backup)
            except OSError:
                pass
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("\n".join(filtered) + "\n")
            updated += 1
        except OSError:
            continue
    return updated


def disable_proxy_user():
    run(["gsettings", "set", "org.gnome.system.proxy", "mode", "none"])
    if shutil.which("kwriteconfig5"):
        run(["kwriteconfig5", "--file", "kioslaverc",
             "--group", "Proxy Settings", "--key", "ProxyType", "0"])


ENV_BEGIN = "# >>> ESPD proxy (ppe-hostname) >>>"
ENV_END = "# <<< ESPD proxy (ppe-hostname) <<<"


def write_env_proxy(host, port, bypass):
    proxy = "http://%s:%s" % (host, port)
    lines = [ENV_BEGIN,
             "http_proxy=" + proxy, "https_proxy=" + proxy, "ftp_proxy=" + proxy,
             "HTTP_PROXY=" + proxy, "HTTPS_PROXY=" + proxy, "FTP_PROXY=" + proxy,
             "no_proxy=" + bypass, "NO_PROXY=" + bypass, ENV_END]
    path = "/etc/environment"
    text = read_text(path) if os.path.exists(path) else ""
    text = re.sub(re.escape(ENV_BEGIN) + r".*?" + re.escape(ENV_END) + r"\n?",
                  "", text, flags=re.S)
    text = text.rstrip("\n")
    if text:
        text += "\n"
    text += "\n".join(lines) + "\n"
    shutil.copy2(path, path + ".bak-" + time.strftime("%Y%m%d-%H%M%S"))
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def remove_env_proxy():
    path = "/etc/environment"
    if not os.path.exists(path):
        return
    text = read_text(path)
    text = re.sub(re.escape(ENV_BEGIN) + r".*?" + re.escape(ENV_END) + r"\n?",
                  "", text, flags=re.S)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


# -------------------------------------------------------------- сертификаты

def builtin_certificate():
    """Достаёт встроенный сертификат во временный файл."""
    import base64 as _b64
    data = _b64.b64decode(CERT_B64)
    fd, path = tempfile.mkstemp(prefix="espd-builtin-", suffix=".crt")
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
    return path


def cert_subject(path):
    result = run(["openssl", "x509", "-in", path, "-noout",
                  "-subject", "-issuer", "-fingerprint", "-sha256", "-dates"])
    return result.stdout.strip() if result.returncode == 0 else ""


def download_certificate(url, destination, timeout=15, direct=False):
    """direct=True — игнорировать переменные http(s)_proxy."""
    request = urllib.request.Request(url, headers={"User-Agent": "ppe-hostname"})
    handler = urllib.request.ProxyHandler({}) if direct else urllib.request.ProxyHandler()
    opener = urllib.request.build_opener(handler)
    with opener.open(request, timeout=timeout) as response:
        data = response.read()
    if b"BEGIN CERTIFICATE" not in data:
        raise RuntimeError("По адресу нет PEM-сертификата")
    with open(destination, "wb") as handle:
        handle.write(data)
    return destination


def _nss_add(certutil, database, path):
    try:
        result = run([certutil, "-A", "-n", "ESPD Root CA", "-t", "C,,",
                      "-i", path, "-d", "sql:" + database], timeout=25)
        return result.returncode == 0, (result.stderr or "").strip()
    except subprocess.TimeoutExpired:
        return False, "таймаут certutil"


def install_cert_user(path):
    messages = []
    certutil = shutil.which("certutil")
    if not certutil:
        return ["certutil не найден — установка в Chromium/Firefox пропущена"]
    database = os.path.expanduser("~/.pki/nssdb")
    os.makedirs(database, exist_ok=True)
    if not os.path.exists(os.path.join(database, "cert9.db")):
        try:
            run([certutil, "-N", "--empty-password", "-d", "sql:" + database],
                timeout=25)
        except subprocess.TimeoutExpired:
            return ["Не удалось создать NSS-базу: таймаут certutil"]
    ok, error = _nss_add(certutil, database, path)
    messages.append("Chromium/Electron: " + ("добавлен" if ok else (error or "ошибка")))
    for profile in glob.glob(os.path.expanduser("~/.mozilla/firefox/*/cert9.db")):
        directory = os.path.dirname(profile)
        ok, error = _nss_add(certutil, directory, path)
        messages.append("Firefox %s: %s" % (
            os.path.basename(directory), "добавлен" if ok else (error or "ошибка")))
    return messages


def install_cert_system(path):
    target = "/usr/local/share/ca-certificates/espd-ca.crt"
    shutil.copy2(path, target)
    os.chmod(target, 0o644)
    result = run(["/usr/sbin/update-ca-certificates"])
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout or "").strip())
    return target


def write_embedded(b64_text, filename):
    """Материализует встроенный файл во временный каталог."""
    import base64 as _b64
    fd, path = tempfile.mkstemp(prefix="ppe-", suffix="-" + filename)
    with os.fdopen(fd, "wb") as handle:
        handle.write(_b64.b64decode("".join(b64_text.split())))
    return path


def download_file(url, destination, timeout=900):
    # 90 секунд не хватало на медленных каналах и на больших драйверах
    request = urllib.request.Request(url, headers={"User-Agent": "ppe-hostname"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        with open(destination, "wb") as handle:
            shutil.copyfileobj(response, handle)
    return destination


def fetch_pantum_files():
    import tarfile
    tmpdir = tempfile.mkdtemp(prefix="pantum-")
    archive = os.path.join(tmpdir, "pantum-driver.tar.gz")
    download_artifact(PANTUM_URL, archive, 900, "pantum-driver.tar.gz")
    with tarfile.open(archive, "r:gz") as handle:
        try:
            handle.extractall(tmpdir, filter="data")
        except TypeError:
            handle.extractall(tmpdir)
    sane_all = glob.glob(os.path.join(tmpdir, "**", "*Sane*.deb"), recursive=True)
    sane = [path for path in sane_all
            if "x86_64" in os.path.basename(path) or "amd64" in os.path.basename(path)]
    if not sane:
        sane = sane_all
    printer = glob.glob(os.path.join(tmpdir, "**", "*Series-3.0.x86_64.deb"),
                        recursive=True)
    if not sane or not printer:
        raise RuntimeError("в архиве Pantum не найдены .deb-пакеты")
    jpeg = os.path.join(tmpdir, "libjpeg8.deb")
    download_artifact(LIBJPEG_URL, jpeg, 900, "libjpeg8.deb")
    return [jpeg, sane[0], printer[0]]


def fetch_package(url, filename, timeout=1800):
    """Скачать пакет во временный каталог.

    /tmp часто смонтирован как tmpfs (в память), а PyCharm и R7-Office весят
    по ~450 МБ — поэтому качаем в /var/tmp на диске, с откатом на /tmp.
    """
    base = "/var/tmp" if os.path.isdir("/var/tmp") else None
    try:
        tmpdir = tempfile.mkdtemp(prefix="ppe-pkg-", dir=base)
    except OSError:
        tmpdir = tempfile.mkdtemp(prefix="ppe-pkg-")
    path = os.path.join(tmpdir, filename)
    try:
        download_artifact(url, path, timeout=timeout, filename=filename)
    except Exception:  # noqa: BLE001
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise
    return path


def fetch_panasonic_rpm():
    tmpdir = tempfile.mkdtemp(prefix="panakvs-")
    path = os.path.join(tmpdir, "libsane-panakvs.rpm")
    download_artifact(PANAKVS_URL, path, 900, "libsane-panakvs.rpm")
    return path


def ensure_packages(names, timeout=APT_TIMEOUT):
    """Поставить пакеты из репозитория и объяснить, если их там нет."""
    env = dict(os.environ, DEBIAN_FRONTEND="noninteractive")
    result = run(["apt-get", "install", "-y"] + list(names), env=env,
                 timeout=timeout)
    if result.returncode != 0:
        output = ((result.stdout or "") + (result.stderr or "")).strip()
        lower = output.lower()
        hint = ""
        if ("unable to locate" in lower or "невозможно найти" in lower
                or "не удалось найти" in lower):
            hint = ("\n\nПакета нет в текущих источниках. Если работаете от "
                    "локального зеркала — обновите его на сервере "
                    "(sudo apt-mirror /etc/apt/mirror.list) и повторите "
                    "«Фикс» → «Обновить списки apt».")
        raise RuntimeError("не удалось установить %s:%s\n%s"
                           % (", ".join(names), hint, output[-500:]))
    return True


def install_deb_paths(paths):
    env = dict(os.environ, DEBIAN_FRONTEND="noninteractive")
    for path in paths:
        directory = os.path.dirname(path) or "."
        name = "./" + os.path.basename(path)
        result = run(["apt-get", "install", "-y", name], cwd=directory, env=env,
                         timeout=APT_TIMEOUT)
        if result.returncode != 0:
            raise RuntimeError((result.stderr or result.stdout or "")[-600:])
    return len(paths)


def install_panasonic_rpm(rpm):
    run(["apt-get", "install", "-y", "libusb-0.1-4", "rpm"],
        timeout=APT_TIMEOUT,
        env=dict(os.environ, DEBIAN_FRONTEND="noninteractive"))
    tmpdir = tempfile.mkdtemp(prefix="panakvs-")
    result = run(["bsdtar", "-xf", rpm, "-C", tmpdir])
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout or "").strip())
    sane_target = "/usr/lib/x86_64-linux-gnu/sane"
    libs = os.path.join(tmpdir, "usr/lib64/sane")
    if os.path.isdir(libs):
        for name in os.listdir(libs):
            shutil.copy2(os.path.join(libs, name), sane_target)
    conf = os.path.join(tmpdir, "etc/sane.d")
    if os.path.isdir(conf):
        for name in os.listdir(conf):
            source = os.path.join(conf, name)
            if os.path.isfile(source):
                shutil.copy2(source, "/etc/sane.d/" + name)
            elif name == "dll.d":
                for item in os.listdir(source):
                    shutil.copy2(os.path.join(source, item), "/etc/sane.d/dll.d/" + item)
    rules = os.path.join(tmpdir, "usr/lib/udev/rules.d")
    if os.path.isdir(rules):
        for name in os.listdir(rules):
            shutil.copy2(os.path.join(rules, name), "/etc/udev/rules.d/" + name)
    run(["udevadm", "control", "--reload-rules"])
    run(["udevadm", "trigger"])
    shutil.rmtree(tmpdir, ignore_errors=True)
    return True


def install_nss_tools():
    result = run(["apt-get", "install", "-y", "libnss3-tools"],
                     timeout=APT_TIMEOUT,
                 env=dict(os.environ, DEBIAN_FRONTEND="noninteractive"))
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout or "").strip())
    return "libnss3-tools установлен"


# ------------------------------------------------------------------- helper

def _invoking_user():
    """Кто запустил утилиту (для пользовательских ярлыков)."""
    import pwd
    uid = os.environ.get("PKEXEC_UID")
    if uid:
        try:
            entry = pwd.getpwuid(int(uid))
            return entry.pw_name, entry.pw_dir, entry.pw_uid, entry.pw_gid
        except (KeyError, ValueError):
            pass
    user = os.environ.get("SUDO_USER")
    if user and user != "root":
        try:
            entry = pwd.getpwnam(user)
            return entry.pw_name, entry.pw_dir, entry.pw_uid, entry.pw_gid
        except KeyError:
            pass
    return None, None, None, None


def _ensure_dir(path, uid=None, gid=None):
    if not os.path.isdir(path):
        os.makedirs(path, exist_ok=True)
        if uid is not None:
            try:
                os.chown(path, uid, gid)
            except OSError:
                pass


def _write_desktop(path, uid=None, gid=None):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(DESKTOP_ENTRY)
    os.chmod(path, 0o644)
    if uid is not None:
        try:
            os.chown(path, uid, gid)
        except OSError:
            pass


def install_self():
    source = self_path()
    if os.path.abspath(source) != INSTALLED_HELPER:
        shutil.copy2(source, INSTALLED_HELPER)
    os.chmod(INSTALLED_HELPER, 0o755)

    _ensure_dir(os.path.dirname(DESKTOP_PATH))
    _write_desktop(DESKTOP_PATH)

    user, home, uid, gid = _invoking_user()
    if home:
        local_apps = os.path.join(home, ".local", "share", "applications")
        _ensure_dir(os.path.join(home, ".local"), uid, gid)
        _ensure_dir(os.path.join(home, ".local", "share"), uid, gid)
        _ensure_dir(local_apps, uid, gid)
        _write_desktop(os.path.join(local_apps, "ppe-hostname.desktop"), uid, gid)

        fly_menu = os.path.join(home, ".fly", "startmenu", "systemapps")
        _ensure_dir(os.path.join(home, ".fly"), uid, gid)
        _ensure_dir(os.path.join(home, ".fly", "startmenu"), uid, gid)
        _ensure_dir(fly_menu, uid, gid)
        _write_desktop(os.path.join(fly_menu, "ppe-hostname.desktop"), uid, gid)

        fly_utility = os.path.join(home, ".fly", "startmenu2", "utility")
        _ensure_dir(os.path.join(home, ".fly", "startmenu2"), uid, gid)
        _ensure_dir(fly_utility, uid, gid)
        _write_desktop(os.path.join(fly_utility, "ppe-hostname.desktop"), uid, gid)

        if shutil.which("update-desktop-database"):
            run(["update-desktop-database", local_apps])
        if shutil.which("kbuildsycoca5"):
            run(["sudo", "-u", user, "kbuildsycoca5", "--noincremental"])

    if shutil.which("update-desktop-database"):
        run(["update-desktop-database", "/usr/share/applications"])


def install_user():
    """Установка ярлыка без root: в профиль текущего пользователя."""
    home = os.path.expanduser("~")
    target = os.path.join(home, ".local", "bin", "ppe-hostname")
    os.makedirs(os.path.dirname(target), exist_ok=True)
    source = self_path()
    if os.path.abspath(source) != os.path.abspath(target):
        shutil.copy2(source, target)
    os.chmod(target, 0o755)

    entry = DESKTOP_ENTRY.replace("Exec=/usr/local/bin/ppe-hostname",
                                  "Exec=" + target)
    targets = [
        os.path.join(home, ".local", "share", "applications", "ppe-hostname.desktop"),
        os.path.join(home, ".fly", "startmenu", "systemapps", "ppe-hostname.desktop"),
        os.path.join(home, ".fly", "startmenu2", "utility", "ppe-hostname.desktop"),
    ]
    for path in targets:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(entry)
        os.chmod(path, 0o644)
    if shutil.which("update-desktop-database"):
        run(["update-desktop-database", os.path.dirname(targets[0])])
    return target


def configure_pending_packages():
    """Донастроить пакеты после убитого apt: иначе система останется полусобранной."""
    env = dict(os.environ, DEBIAN_FRONTEND="noninteractive")
    try:
        result = run(["dpkg", "--configure", "-a"], env=env, timeout=APT_TIMEOUT)
    except subprocess.TimeoutExpired:
        return ("Пакеты донастроить не успели — откройте «Фикс» → "
                "«Починить dpkg/apt» и дождитесь завершения.")
    output = ((result.stderr or "") + (result.stdout or "")).strip()
    if result.returncode == 0:
        return "Распакованные до обрыва пакеты донастроены (dpkg --configure -a)."
    return ("Донастроить все пакеты не удалось — «Фикс» → «Починить dpkg/apt»."
            + ("\n" + output[-600:] if output else ""))


def helper_main(argv):
    action = argv[0]
    payload = argv[1] if len(argv) > 1 else ""
    try:
        if action == "--install":
            install_self()
            print("OK\tinstalled")
            return 0
        if action == "--install-user":
            path = install_user()
            print("OK\t" + path)
            return 0
        if action == "--apply":
            new_name = payload.strip().lower()
            if not NAME_RE.match(new_name):
                print("ERROR\tНедопустимое имя: " + new_name)
                return 2
            old_name, changes, backup = apply_hostname(new_name)
            print("OK\t%s\t%s\t%s" % (old_name, new_name, backup))
            return 0
        if action == "--net-static":
            device, address, gw, dns, mtu = payload.split("|")
            name = apply_network(device, address, gw, dns, mtu)
            print("OK\t" + name)
            return 0
        if action == "--net-dhcp":
            name = apply_dhcp(payload)
            print("OK\t" + name)
            return 0
        if action == "--wifi-connect":
            device, ssid, password, hidden = payload.split("|")
            command = ["nmcli", "device", "wifi", "connect", ssid, "ifname", device]
            if password:
                command += ["password", password]
            if hidden == "1":
                command += ["hidden", "yes"]
            result = run(command)
            if result.returncode != 0:
                raise RuntimeError((result.stderr or result.stdout or "").strip())
            print("OK\t" + ssid)
            return 0
        if action == "--apt-install":
            paths = [item for item in payload.split("|") if item]
            install_deb_paths(paths)
            print("OK\t%d" % len(paths))
            return 0
        if action == "--panasonic-install":
            install_panasonic_rpm(payload)
            print("OK\tpanasonic")
            return 0
        if action == "--apt-online":
            names = [item for item in payload.split("|") if item]
            env = dict(os.environ, DEBIAN_FRONTEND="noninteractive")
            result = run(["apt-get", "install", "-y"] + names, env=env,
                         timeout=APT_TIMEOUT)
            text = (result.stdout or "") + (result.stderr or "")
            lower = text.lower()
            if result.returncode != 0 and (
                    "unable to locate" in lower or "невозможно найти" in lower
                    or "не удалось найти" in lower):
                restore_apt_repos()
                update = run(["apt-get", "update", "-y"], env=env,
                             timeout=APT_TIMEOUT)
                update_text = (update.stdout or "") + (update.stderr or "")
                if "failed to fetch" in update_text.lower() or \
                        "не удалось загрузить" in update_text.lower():
                    raise RuntimeError(update_text[-1200:])
                result = run(["apt-get", "install", "-y"] + names, env=env,
                             timeout=APT_TIMEOUT)
                text = (result.stdout or "") + (result.stderr or "")
            if result.returncode != 0:
                raise RuntimeError(text[-800:])
            print("OK\t" + ",".join(names))
            return 0
        if action == "--touchpad-persist":
            path = save_touchpad_xorg()
            print("OK\t" + path)
            return 0
        if action == "--install-archive":
            archive = payload
            tmpdir = tempfile.mkdtemp(prefix="arch-")
            with tarfile.open(archive) as handle:
                try:
                    handle.extractall(tmpdir, filter="data")
                except TypeError:
                    handle.extractall(tmpdir)
            debs = []
            for root, _, files in os.walk(tmpdir):
                for name in files:
                    if name.endswith(".deb"):
                        debs.append(os.path.join(root, name))
            if not debs:
                raise RuntimeError("в архиве не найдено .deb-пакетов")
            install_deb_paths(sorted(debs))
            print("OK\t%d" % len(debs))
            return 0
        if action == "--install-csp-archive":
            archive = payload
            tmpdir = tempfile.mkdtemp(prefix="csp-")
            with tarfile.open(archive) as handle:
                try:
                    handle.extractall(tmpdir, filter="data")
                except TypeError:
                    handle.extractall(tmpdir)
            debs = []
            for root, _, files in os.walk(tmpdir):
                for name in files:
                    if name.endswith(".deb"):
                        debs.append(os.path.join(root, name))
            # берём все пакеты КриптоПро из архива (как штатный install.sh):
            # capilite, kc1, ca-certs, import-ca-certs, pki-* и модули чтения
            wanted = [path for path in debs
                      if os.path.basename(path).startswith(("lsb-cprocsp-",
                                                            "cprocsp-"))]
            if not wanted:
                raise RuntimeError("в архиве не найдены пакеты КриптоПро")
            # модули сканеров КриптоПро требуют sane из репозитория
            ensure_packages(["sane"])
            install_deb_paths(sorted(wanted))
            print("OK\t%d" % len(wanted))
            return 0
        if action == "--install-rutoken":
            install_rutoken_library()
            print("OK\trutoken")
            return 0
        if action == "--fix-token":
            fix_token_service()
            print("OK\tpcscd")
            return 0
        if action == "--fix-timepolkit":
            user = os.environ.get("SUDO_USER") or ""
            uid = os.environ.get("PKEXEC_UID")
            if uid:
                try:
                    import pwd
                    user = pwd.getpwuid(int(uid)).pw_name
                except Exception:  # noqa: BLE001
                    pass
            if not user or user == "root":
                user = "k1"
            path = install_timedate_rule(user)
            run(["systemctl", "try-restart", "polkit"])
            time.sleep(1)
            print("OK\t" + path)
            return 0
        if action == "--fix-polkit":
            user = os.environ.get("SUDO_USER") or ""
            uid = os.environ.get("PKEXEC_UID")
            if uid:
                try:
                    import pwd
                    user = pwd.getpwuid(int(uid)).pw_name
                except Exception:  # noqa: BLE001
                    pass
            if not user or user == "root":
                user = "k1"
            path = install_polkit_rule(user)
            print("OK\t" + path)
            return 0
        if action == "--mirror-host":
            print("OK\t" + set_mirror_host(payload))
            return 0
        if action == "--mirror-host-off":
            clear_mirror_host()
            print("OK\tremoved")
            return 0
        if action == "--apt-update":
            print("OK\t" + apt_update_tail())
            return 0
        if action == "--set-local-apt":
            print("OK\t" + write_local_apt_repo())
            return 0
        if action == "--unset-local-apt":
            print("OK\t" + remove_local_apt_repo())
            return 0
        if action == "--fix-repos":
            restore_apt_repos()
            result = run(["apt-get", "update", "-y"],
                         env=dict(os.environ, DEBIAN_FRONTEND="noninteractive"),
                         timeout=APT_TIMEOUT)
            output = (result.stdout or "") + (result.stderr or "")
            lower = output.lower()
            if result.returncode != 0 or "failed to fetch" in lower or \
                    "не удалось загрузить" in lower or "could not connect" in lower:
                raise RuntimeError(output[-1200:])
            print("OK\trepos")
            return 0
        if action == "--fix-dpkg":
            env = dict(os.environ, DEBIAN_FRONTEND="noninteractive")
            commands = [
                ["dpkg", "--configure", "-a"],
                ["apt-get", "-f", "install", "-y"],
                ["apt-get", "install", "-y", "--fix-broken"],
            ]
            last = None
            for command in commands:
                last = run(command, env=env, timeout=APT_TIMEOUT)
            if last is not None and last.returncode != 0:
                raise RuntimeError((last.stderr or last.stdout or "")[-600:])
            print("OK\tdpkg")
            return 0
        if action == "--install-pantum":
            sane = write_embedded(PANTUM_SANE_B64, "pantum-sane.deb")
            printer = write_embedded(PANTUM_PRN_B64, "pantum-printer.deb")
            jpeg = write_embedded(LIBJPEG_B64, "libjpeg8.deb")
            install_deb_paths([jpeg, sane, printer])
            print("OK\tpantum")
            return 0
        if action == "--install-panasonic":
            rpm = write_embedded(PANAKVS_B64, "panakvs.rpm")
            install_panasonic_rpm(rpm)
            print("OK\tpanasonic")
            return 0
        if action == "--install-xerox":
            airscan = write_embedded(SANE_AIRSCAN_B64, "sane-airscan.deb")
            ippusb = write_embedded(IPP_USB_B64, "ipp-usb.deb")
            install_deb_paths([airscan, ippusb])
            print("OK\txerox")
            return 0
        if action == "--env-proxy":
            host, port, bypass = payload.split("|")
            write_env_proxy(host, port, bypass)
            print("OK\tenvironment")
            return 0
        if action == "--env-proxy-off":
            remove_env_proxy()
            print("OK\tenvironment")
            return 0
        if action == "--cert-system":
            target = install_cert_system(payload)
            print("OK\t" + target)
            return 0
        if action == "--nss-tools":
            print("OK\t" + install_nss_tools())
            return 0
    except subprocess.TimeoutExpired as error:  # noqa: BLE001
        command = (error.cmd if isinstance(error.cmd, str)
                   else " ".join(error.cmd or []))
        minutes = int((error.timeout or 0) // 60) or 1
        message = "Операция не уложилась в %d мин (%s)." % (minutes, command)
        if "apt" in command or "dpkg" in command:
            # apt убили посреди транзакции: пакеты распакованы, но не настроены
            message += "\n" + configure_pending_packages()
        else:
            message += "\nОперация прервана по таймауту — повторите её."
        print("ERROR\t" + message)
        return 1
    except Exception as error:  # noqa: BLE001
        print("ERROR\t" + str(error))
        return 1
    print("ERROR\tНеизвестное действие: " + action)
    return 2


# ---------------------------------------------------------------------- GUI

def gui_main():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title(APP_TITLE)
    root.geometry("980x740")
    root.minsize(920, 680)
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    bottom = ttk.Frame(root, padding=(10, 0, 10, 10))
    bottom.pack(side="bottom", fill="x")

    busy_frame = ttk.Frame(root, padding=(12, 4, 12, 0))
    busy_label = ttk.Label(busy_frame, text="", foreground="#555555")
    busy_label.pack(side="left")
    busy_bar = ttk.Progressbar(busy_frame, mode="indeterminate", length=220)
    busy_bar.pack(side="left", padx=8)

    notebook = ttk.Notebook(root)
    notebook.pack(fill="both", expand=True, padx=10, pady=(10, 4))

    def status_label(parent):
        return ttk.Label(parent, text="", foreground="#555555", wraplength=700)

    # ----- вкладка «С чего начать»: жёсткая последовательность шагов
    tab_start = ttk.Frame(notebook, padding=12)
    ttk.Label(tab_start, text="С чего начать",
              font=("Sans", 12, "bold")).pack(anchor="w")
    ttk.Label(tab_start,
              text="Шаги идут сверху вниз. «Открыть» переключает на нужную вкладку, "
                   "«Далее» ведёт по порядку, «Проверить всё» собирает отчёт "
                   "о состоянии машины. Пароль администратора спрашивается "
                   "один раз за запуск.",
              wraplength=800, foreground="#444444").pack(anchor="w", pady=(4, 8))

    steps = [
        ("Имя компьютера", "Уникальное имя в сети ППЭ и запись в /etc/hosts."),
        ("Сеть: IP, шлюз, DNS", "Статический адрес, DNS 95.167.167.95/.96, MTU 1500."),
        ("Wi-Fi", "Если станция подключена по беспроводной сети."),
        ("Прокси ЕСПД", "10.0.<код региона>.52:3128 — системно и в Firefox."),
        ("Сертификат ЕСПД", "Корневой сертификат в системное хранилище и NSS."),
        ("Программы КЕГЭ", "Python, G++, GDB, JDK, IDE, офис, PDF, архивы."),
        ("Оборудование", "Драйверы Pantum/Panasonic/Xerox, токены, КриптоПро."),
        ("Проверка и исправление", "Репозитории, dpkg, polkit, локальное зеркало."),
    ]
    start_list = ttk.Frame(tab_start)
    start_list.pack(fill="x")
    for number, (title, hint) in enumerate(steps, start=1):
        row = ttk.Frame(start_list)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text="%d." % number, width=3,
                  font=("Sans", 10, "bold")).pack(side="left", anchor="n")
        ttk.Label(row, text=title, width=25,
                  font=("Sans", 10, "bold")).pack(side="left", anchor="n")
        ttk.Label(row, text=hint, wraplength=430,
                  foreground="#444444").pack(side="left", anchor="n")
        ttk.Button(row, text="Открыть", width=9,
                   command=lambda i=number: notebook.select(i)).pack(side="right")

    start_buttons = ttk.Frame(tab_start)
    start_buttons.pack(fill="x", pady=(10, 0))

    def next_step():
        current = notebook.index(notebook.select())
        notebook.select(min(current + 1, len(steps)))

    ttk.Button(start_buttons, text="Далее →",
               command=next_step).pack(side="left")

    start_status = status_label(tab_start)
    start_status.pack(anchor="w", pady=(10, 0))

    def show_report(title, body):
        window = tk.Toplevel(root)
        window.title(title)
        window.transient(root)
        window.geometry("780x540")
        frame = ttk.Frame(window, padding=10)
        frame.pack(fill="both", expand=True)
        box = tk.Text(frame, wrap="word", font=("Monospace", 9))
        scroll = ttk.Scrollbar(frame, orient="vertical", command=box.yview)
        box.configure(yscrollcommand=scroll.set)
        box.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        box.insert("end", body)
        box.configure(state="disabled")
        ttk.Button(window, text="Закрыть",
                   command=window.destroy).pack(pady=(0, 10))

    def check_all_start():
        def work():
            parts = ["Имя ПК: " + current_hostname(), ""]
            devices = ethernet_devices()
            parts.append(network_info_text(devices[0]) if devices
                         else "Проводной интерфейс не найден")
            parts.append("")
            try:
                env_text = read_text("/etc/environment")
            except OSError:
                env_text = ""
            parts.append("Прокси в /etc/environment: " +
                         ("настроен" if "proxy" in env_text.lower()
                          else "не настроен"))
            cert_path = "/usr/local/share/ca-certificates/espd-ca.crt"
            parts.append("Сертификат ЕСПД: " +
                         ("установлен" if os.path.exists(cert_path)
                          else "не установлен"))
            parts.append("")
            parts.append(kege_status_text())
            parts.append("")
            parts.append(scanners_text())
            parts.append("")
            parts.append(dpkg_status_text())
            parts.append("")
            parts.append(mirror_status(probe=True))
            return "\n".join(parts)

        def done(text):
            start_status.configure(text="Проверка выполнена", foreground="#1b6b1b")
            show_report("Проверка состояния рабочего места", text)

        run_in_thread("Проверка состояния…", work, done)

    ttk.Button(start_buttons, text="Проверить всё",
               command=check_all_start).pack(side="left", padx=6)

    # ----- вкладка «Имя ПК»
    tab_host = ttk.Frame(notebook, padding=12)
    tab_equip = ttk.Frame(notebook, padding=12)
    tab_kege = ttk.Frame(notebook, padding=12)
    tab_fix = ttk.Frame(notebook, padding=12)
    fix_canvas = tk.Canvas(tab_fix, highlightthickness=0)
    fix_scroll = ttk.Scrollbar(tab_fix, orient="vertical", command=fix_canvas.yview)
    fix_body = ttk.Frame(fix_canvas)
    fix_window = fix_canvas.create_window((0, 0), window=fix_body, anchor="nw")

    def fix_update_scroll(_event=None):
        height = fix_canvas.bbox("all")[3] if fix_canvas.bbox("all") else 0
        fix_canvas.configure(scrollregion=(0, 0, fix_canvas.winfo_width(), height))

    fix_body.bind("<Configure>", fix_update_scroll)

    def fix_resize(event):
        fix_canvas.itemconfigure(fix_window, width=event.width)
        fix_update_scroll()

    fix_canvas.bind("<Configure>", fix_resize)

    def fix_wheel(event):
        if getattr(event, "num", None) == 4 or getattr(event, "delta", 0) > 0:
            fix_canvas.yview_scroll(-1, "units")
        else:
            fix_canvas.yview_scroll(1, "units")

    fix_canvas.bind("<Enter>", lambda e: (fix_canvas.bind_all("<Button-4>", fix_wheel),
                                          fix_canvas.bind_all("<Button-5>", fix_wheel),
                                          fix_canvas.bind_all("<MouseWheel>", fix_wheel)))
    fix_canvas.bind("<Leave>", lambda e: (fix_canvas.unbind_all("<Button-4>"),
                                          fix_canvas.unbind_all("<Button-5>"),
                                          fix_canvas.unbind_all("<MouseWheel>")))
    fix_canvas.configure(yscrollcommand=fix_scroll.set)
    fix_canvas.pack(side="left", fill="both", expand=True)
    fix_scroll.pack(side="right", fill="y")
    kege_canvas = tk.Canvas(tab_kege, highlightthickness=0)
    kege_scroll = ttk.Scrollbar(tab_kege, orient="vertical", command=kege_canvas.yview)
    kege_body = ttk.Frame(kege_canvas)
    kege_window = kege_canvas.create_window((0, 0), window=kege_body, anchor="nw")

    def kege_update_scroll(_event=None):
        height = kege_canvas.bbox("all")[3] if kege_canvas.bbox("all") else 0
        kege_canvas.configure(scrollregion=(0, 0, kege_canvas.winfo_width(), height))

    kege_body.bind("<Configure>", kege_update_scroll)

    def kege_resize(event):
        kege_canvas.itemconfigure(kege_window, width=event.width)
        kege_update_scroll()

    kege_canvas.bind("<Configure>", kege_resize)

    def kege_wheel(event):
        if getattr(event, "num", None) == 4 or getattr(event, "delta", 0) > 0:
            kege_canvas.yview_scroll(-1, "units")
        else:
            kege_canvas.yview_scroll(1, "units")

    kege_canvas.bind("<Enter>", lambda e: (kege_canvas.bind_all("<Button-4>", kege_wheel),
                                           kege_canvas.bind_all("<Button-5>", kege_wheel),
                                           kege_canvas.bind_all("<MouseWheel>", kege_wheel)))
    kege_canvas.bind("<Leave>", lambda e: (kege_canvas.unbind_all("<Button-4>"),
                                           kege_canvas.unbind_all("<Button-5>"),
                                           kege_canvas.unbind_all("<MouseWheel>")))
    kege_canvas.configure(yscrollcommand=kege_scroll.set)
    kege_canvas.pack(side="left", fill="both", expand=True)
    kege_scroll.pack(side="right", fill="y")
    ttk.Label(tab_host, text="Уникальное имя компьютера (hostname)",
              font=("Sans", 12, "bold")).pack(anchor="w")
    ttk.Label(tab_host, text=HINT, wraplength=700, foreground="#444444").pack(anchor="w", pady=(4, 8))
    ttk.Label(tab_host, text="Текущее имя: %s" % current_hostname(),
              font=("Monospace", 11, "bold")).pack(anchor="w")
    host_row = ttk.Frame(tab_host)
    host_row.pack(fill="x", pady=(8, 0))
    ttk.Label(host_row, text="Новое имя:").pack(side="left")
    host_entry = ttk.Entry(host_row, font=("Monospace", 11))
    host_entry.pack(side="left", fill="x", expand=True, padx=8)
    host_status = status_label(tab_host)
    host_status.pack(anchor="w", pady=(6, 0))
    host_preview = tk.Text(tab_host, height=6, wrap="word", font=("Monospace", 9),
                           state="disabled", background="#f7f7f7")
    host_preview.pack(fill="both", expand=True, pady=(8, 0))
    host_buttons = ttk.Frame(tab_host)
    host_buttons.pack(fill="x", pady=(8, 0))

    def validate_host(*_):
        name = host_entry.get().strip().lower()
        if not name:
            host_status.configure(text="Введите имя, например ppe77-01", foreground="#b00020")
            return None
        if not NAME_RE.match(name):
            host_status.configure(text="Только a-z, 0-9 и дефис, без дефиса по краям",
                                  foreground="#b00020")
            return None
        host_status.configure(text="Имя корректно", foreground="#1b6b1b")
        return name

    def preview_host(name):
        _, changes = build_plan(current_hostname(), name, DEFAULT_HOSTS)
        host_preview.configure(state="normal")
        host_preview.delete("1.0", "end")
        for before, after in changes or [("", "Изменений не требуется")]:
            host_preview.insert("end", "Было:  %s\nСтанет: %s\n\n" % (before.strip(), after.strip()))
        host_preview.configure(state="disabled")

    def apply_host():
        name = validate_host()
        if not name or not messagebox.askyesno(APP_TITLE, "Изменить имя на «%s»?" % name):
            return
        result = privileged(["--apply", name])
        handle_result(result, "Имя изменено", host_status)

    host_entry.bind("<KeyRelease>", validate_host)
    ttk.Button(host_buttons, text="Проверить",
               command=lambda: preview_host(validate_host() or "")).pack(side="left")
    ttk.Button(host_buttons, text="Применить", command=apply_host).pack(side="right")

    # ----- вкладка «Сеть (IP)»
    tab_net = ttk.Frame(notebook, padding=12)
    ttk.Label(tab_net, text="Статический IP-адрес (диапазон ЕСПД)",
              font=("Sans", 12, "bold")).pack(anchor="w")
    ttk.Label(tab_net,
              text="IP-адрес, маску и шлюз возьмите из выданного диапазона. "
                   "DNS по инструкции: 95.167.167.95 и 95.167.167.96, MTU 1500.",
              wraplength=700, foreground="#444444").pack(anchor="w", pady=(4, 8))

    net_form = ttk.Frame(tab_net)
    net_form.pack(fill="x")
    ttk.Label(net_form, text="Интерфейс:").grid(row=0, column=0, sticky="w", pady=3)
    device_combo = ttk.Combobox(net_form, values=network_devices(), width=14)
    device_combo.grid(row=0, column=1, sticky="w", padx=8)
    if device_combo["values"]:
        device_combo.set(device_combo["values"][0])

    fields = [("IP-адрес:", "ip"), ("Маска / префикс:", "mask"),
              ("Шлюз:", "gw"), ("DNS 1:", "dns1"), ("DNS 2:", "dns2"), ("MTU:", "mtu")]
    entries = {}
    for index, (label, key) in enumerate(fields, start=1):
        ttk.Label(net_form, text=label).grid(row=index, column=0, sticky="w", pady=3)
        entry = ttk.Entry(net_form, width=28, font=("Monospace", 10))
        entry.grid(row=index, column=1, sticky="w", padx=8, pady=3)
        entries[key] = entry
    entries["mask"].insert(0, "255.255.255.0")
    entries["dns1"].insert(0, "95.167.167.95")
    entries["dns2"].insert(0, "95.167.167.96")
    entries["mtu"].insert(0, "1500")

    net_buttons = ttk.Frame(tab_net)
    net_buttons.pack(side="bottom", fill="x", pady=(8, 0))
    net_status = status_label(tab_net)
    net_status.pack(side="bottom", anchor="w", pady=(4, 0))

    info_frame = ttk.LabelFrame(tab_net, text="Текущие настройки", padding=8)
    info_frame.pack(fill="both", expand=True, pady=(8, 0))
    net_info = tk.Text(info_frame, height=5, wrap="word", font=("Monospace", 9),
                       state="disabled", background="#f7f7f7")
    net_scroll = ttk.Scrollbar(info_frame, orient="vertical", command=net_info.yview)
    net_info.configure(yscrollcommand=net_scroll.set)
    net_scroll.pack(side="right", fill="y")
    net_info.pack(side="left", fill="both", expand=True)

    def refresh_net_info():
        device = device_combo.get().strip()
        text = network_info_text(device) if device else "Устройство не выбрано"
        net_info.configure(state="normal")
        net_info.delete("1.0", "end")
        net_info.insert("end", text)
        net_info.configure(state="disabled")

    device_combo.bind("<<ComboboxSelected>>", lambda event: refresh_net_info())
    root.after(800, refresh_net_info)

    def apply_net():
        device = device_combo.get().strip()
        try:
            ip, prefix, gw, dns = validate_network(
                entries["ip"].get(), entries["mask"].get(), entries["gw"].get(),
                entries["dns1"].get() + "," + entries["dns2"].get())
        except ValueError as error:
            messagebox.showerror(APP_TITLE, "Проверьте параметры сети:\n" + str(error))
            return
        if not messagebox.askyesno(
                APP_TITLE,
                "Назначить %s/%d на %s?\nШлюз: %s\nDNS: %s\n\n"
                "Сетевое соединение будет перезапущено." % (ip, prefix, device, gw, ", ".join(dns))):
            return
        refresh_net_info()
        result = privileged(["--net-static",
                             "%s|%s/%d|%s|%s|%s" % (device, ip, prefix, gw,
                                                     ",".join(dns), entries["mtu"].get().strip())])
        handle_result(result, "Сетевые настройки применены", net_status)

    def apply_dhcp_click():
        device = device_combo.get().strip()
        if not messagebox.askyesno(APP_TITLE, "Вернуть автоматическое получение IP (DHCP) на %s?" % device):
            return
        handle_result(privileged(["--net-dhcp", device]), "Включён DHCP", net_status)
        refresh_net_info()

    ttk.Button(net_buttons, text="Применить статический IP", command=apply_net).pack(side="left")
    ttk.Button(net_buttons, text="Вернуть DHCP", command=apply_dhcp_click).pack(side="left", padx=8)

    # ----- вкладка «Wi-Fi»
    tab_wifi = ttk.Frame(notebook, padding=12)
    ttk.Label(tab_wifi, text="Подключение к Wi-Fi",
              font=("Sans", 12, "bold")).pack(anchor="w")
    ttk.Label(tab_wifi,
              text="Выберите сеть и введите пароль. Список обновляется кнопкой «Найти сети».",
              wraplength=700, foreground="#444444").pack(anchor="w", pady=(4, 8))

    wifi_top = ttk.Frame(tab_wifi)
    wifi_top.pack(fill="x")
    ttk.Label(wifi_top, text="Адаптер:").pack(side="left")
    wifi_combo = ttk.Combobox(wifi_top, values=wifi_devices(), width=14)
    wifi_combo.pack(side="left", padx=8)
    if wifi_combo["values"]:
        wifi_combo.set(wifi_combo["values"][0])

    wifi_tree = ttk.Treeview(tab_wifi, columns=("ssid", "signal", "security"),
                             show="headings", height=8)
    wifi_tree.heading("ssid", text="Сеть")
    wifi_tree.heading("signal", text="Сигнал")
    wifi_tree.heading("security", text="Защита")
    wifi_tree.column("ssid", width=340)
    wifi_tree.column("signal", width=80, anchor="center")
    wifi_tree.column("security", width=180)
    wifi_tree.pack(fill="both", expand=True, pady=(8, 0))

    wifi_status = status_label(tab_wifi)
    wifi_status.pack(anchor="w", pady=(6, 0))

    wifi_pass_frame = ttk.Frame(tab_wifi)
    wifi_pass_frame.pack(fill="x", pady=(6, 0))
    ttk.Label(wifi_pass_frame, text="Пароль:").pack(side="left")
    wifi_password = ttk.Entry(wifi_pass_frame, show="*", width=30)
    wifi_password.pack(side="left", padx=8)
    show_password = tk.BooleanVar(value=False)

    def toggle_password():
        wifi_password.configure(show="" if show_password.get() else "*")

    ttk.Checkbutton(wifi_pass_frame, text="Показать", variable=show_password,
                    command=toggle_password).pack(side="left")

    hidden_frame = ttk.Frame(tab_wifi)
    hidden_frame.pack(fill="x", pady=(6, 0))
    ttk.Label(hidden_frame, text="Имя скрытой сети (необязательно):").pack(side="left")
    wifi_hidden = ttk.Entry(hidden_frame, width=28)
    wifi_hidden.pack(side="left", padx=8)

    wifi_buttons = ttk.Frame(tab_wifi)
    wifi_buttons.pack(fill="x", pady=(8, 0))

    def scan_wifi():
        device = wifi_combo.get().strip()
        if not device:
            messagebox.showerror(APP_TITLE, "Не найден Wi-Fi адаптер.")
            return
        wifi_status.configure(text="Поиск сетей…", foreground="#555555")
        root.update_idletasks()
        networks = wifi_networks(device)
        for item in wifi_tree.get_children():
            wifi_tree.delete(item)
        for ssid, signal, security in networks:
            wifi_tree.insert("", "end", values=(ssid or "(скрытая)", signal, security))
        wifi_status.configure(text="Найдено сетей: %d" % len(networks),
                              foreground="#1b6b1b")

    def connect_wifi():
        device = wifi_combo.get().strip()
        hidden_ssid = wifi_hidden.get().strip()
        selection = wifi_tree.selection()
        ssid = hidden_ssid or (wifi_tree.item(selection[0], "values")[0] if selection else "")
        if not device:
            messagebox.showerror(APP_TITLE, "Не найден Wi-Fi адаптер.")
            return
        if not ssid:
            messagebox.showerror(APP_TITLE, "Выберите сеть или введите имя скрытой сети.")
            return
        password = wifi_password.get()
        if not messagebox.askyesno(APP_TITLE, "Подключиться к сети «%s»?" % ssid):
            return
        result = privileged(["--wifi-connect", "%s|%s|%s|%d" %
                             (device, ssid, password, 1 if hidden_ssid else 0)])
        handle_result(result, "Подключение выполнено", wifi_status)

    ttk.Button(wifi_buttons, text="Найти сети", command=scan_wifi).pack(side="left")
    ttk.Button(wifi_buttons, text="Подключить", command=connect_wifi).pack(side="right")

    # ----- вкладка «Оборудование» (создана второй вкладкой)
    canvas = tk.Canvas(tab_equip, highlightthickness=0)
    scrollbar = ttk.Scrollbar(tab_equip, orient="vertical", command=canvas.yview)
    content = ttk.Frame(canvas)
    window = canvas.create_window((0, 0), window=content, anchor="nw")
    def update_scrollregion(_event=None):
        height = canvas.bbox("all")[3] if canvas.bbox("all") else 0
        canvas.configure(scrollregion=(0, 0, canvas.winfo_width(), height))

    content.bind("<Configure>", update_scrollregion)

    def resize_content(event):
        canvas.itemconfigure(window, width=event.width)
        update_scrollregion()

    canvas.bind("<Configure>", resize_content)

    def on_wheel(event):
        if getattr(event, "num", None) == 4 or getattr(event, "delta", 0) > 0:
            canvas.yview_scroll(-1, "units")
        else:
            canvas.yview_scroll(1, "units")

    def bind_wheel(_event):
        canvas.bind_all("<Button-4>", on_wheel)
        canvas.bind_all("<Button-5>", on_wheel)
        canvas.bind_all("<MouseWheel>", on_wheel)

    def unbind_wheel(_event):
        canvas.unbind_all("<Button-4>")
        canvas.unbind_all("<Button-5>")
        canvas.unbind_all("<MouseWheel>")

    canvas.bind("<Enter>", bind_wheel)
    canvas.bind("<Leave>", unbind_wheel)
    canvas.configure(yscrollcommand=scrollbar.set)
    canvas.pack(side="left", fill="both", expand=True)
    scrollbar.pack(side="right", fill="y")

    ttk.Label(content, text="Оборудование и ПО для ППЭ",
              font=("Sans", 12, "bold")).pack(anchor="w")

    equip_info = tk.Text(content, height=6, wrap="word", font=("Monospace", 9),
                         state="disabled", background="#f7f7f7")
    equip_info.pack(fill="x", pady=(6, 4))
    equip_status = status_label(content)

    def refresh_equip():
        equip_info.configure(state="normal")
        equip_info.delete("1.0", "end")
        equip_info.insert("end", components_text())
        equip_info.configure(state="disabled")

    root.after(600, refresh_equip)

    scan_frame = ttk.LabelFrame(content, text="Сканеры и принтеры", padding=8)
    scan_frame.pack(fill="x", pady=(4, 0))
    scan_buttons = ttk.Frame(scan_frame)
    scan_buttons.pack(fill="x")

    def install_pantum():
        run_in_thread(
            "Установка драйвера Pantum…",
            lambda: privileged(["--install-pantum"]),
            lambda result: (handle_result(result, "Драйвер Pantum установлен", equip_status),
                            refresh_equip()))

    def install_panasonic():
        run_in_thread(
            "Установка драйвера Panasonic…",
            lambda: privileged(["--install-panasonic"]),
            lambda result: (handle_result(result, "Драйвер Panasonic установлен", equip_status),
                            refresh_equip()))

    def install_xerox():
        run_in_thread(
            "Установка поддержки Xerox…",
            lambda: privileged(["--install-xerox"]),
            lambda result: (handle_result(result, "Поддержка Xerox установлена", equip_status),
                            refresh_equip()))

    def check_scanners():
        text = scanners_text()
        equip_info.configure(state="normal")
        equip_info.delete("1.0", "end")
        equip_info.insert("end", text)
        equip_info.configure(state="disabled")
        equip_status.configure(text="Список сканеров обновлён", foreground="#1b6b1b")

    def printer_settings():
        if shutil.which("system-config-printer"):
            subprocess.Popen(["system-config-printer"])
        else:
            messagebox.showinfo(APP_TITLE, "Откройте настройки принтеров в системе.")

    scan_buttons2 = ttk.Frame(scan_frame)
    scan_buttons2.pack(fill="x", pady=(6, 0))

    if has_embedded("PANTUM_SANE_B64"):
        ttk.Button(scan_buttons, text="Установить Pantum",
                   command=install_pantum).pack(side="left")
    if has_embedded("PANAKVS_B64"):
        ttk.Button(scan_buttons, text="Установить Panasonic",
                   command=install_panasonic).pack(side="left", padx=6)
    ttk.Button(scan_buttons, text="Поддержка Xerox",
               command=install_xerox).pack(side="left")
    if not (has_embedded("PANTUM_SANE_B64") and has_embedded("PANAKVS_B64")):
        ttk.Label(scan_buttons,
                  text="Встроенных драйверов нет — используйте загрузку из интернета ниже.",
                  foreground="#8a6d00").pack(side="left", padx=6)
    ttk.Button(scan_buttons2, text="Проверить сканеры",
               command=check_scanners).pack(side="left")
    ttk.Button(scan_buttons2, text="Настройка принтеров",
               command=printer_settings).pack(side="left", padx=6)

    token_frame = ttk.LabelFrame(content, text="Токен (Рутокен / JaCarta)", padding=8)
    token_frame.pack(fill="x", pady=(6, 0))
    token_info = tk.Text(token_frame, height=4, wrap="word", font=("Monospace", 9),
                         state="disabled", background="#f7f7f7")
    token_info.pack(fill="x", pady=(0, 0))
    token_status = status_label(token_frame)
    token_status.pack(anchor="w", pady=(4, 0))

    def refresh_token():
        token_info.configure(state="normal")
        token_info.delete("1.0", "end")
        token_info.insert("end", token_status_text())
        token_info.configure(state="disabled")

    root.after(700, refresh_token)

    def fix_token():
        run_in_thread(
            "Перезапуск службы смарт-карт…",
            lambda: privileged(["--fix-token"]),
            lambda result: (handle_result(result, "Служба pcscd перезапущена",
                                          token_status),
                            refresh_token()))

    token_buttons = ttk.Frame(token_frame)
    token_buttons.pack(fill="x", pady=(6, 0))
    ttk.Button(token_buttons, text="Проверить токен",
               command=refresh_token).pack(side="left")
    ttk.Button(token_buttons, text="Перезапустить pcscd",
               command=fix_token).pack(side="left", padx=8)

    def install_rutoken():
        run_in_thread(
            "Установка библиотеки Рутокен…",
            lambda: privileged(["--install-rutoken"]),
            lambda result: (handle_result(result, "Библиотека Рутокен установлена",
                                          token_status), refresh_token()))

    ttk.Button(token_buttons, text="Установить библиотеку Рутокен",
               command=install_rutoken).pack(side="left")

    online_frame = ttk.LabelFrame(content, text="Загрузка драйверов из интернета",
                                   padding=8)
    online_frame.pack(fill="x", pady=(6, 0))
    ttk.Label(online_frame,
              text="Если встроенных драйверов нет, их можно скачать и установить "
                   "автоматически (нужен доступ в интернет).",
              wraplength=780, foreground="#444444").pack(anchor="w")
    online_buttons = ttk.Frame(online_frame)
    online_buttons.pack(fill="x", pady=(6, 0))

    def online_pantum():
        def work():
            files = fetch_pantum_files()
            return privileged(["--apt-install", "|".join(files)])

        run_in_thread(
            "Скачивание и установка Pantum…", work,
            lambda result: (handle_result(result, "Pantum установлен из интернета",
                                          equip_status), refresh_equip()),
            failed=lambda error: messagebox.showerror(
                APP_TITLE, "Не удалось скачать драйвер Pantum:\n" + str(error)))

    def online_panasonic():
        def work():
            rpm = fetch_panasonic_rpm()
            return privileged(["--panasonic-install", rpm])

        run_in_thread(
            "Скачивание и установка Panasonic…", work,
            lambda result: (handle_result(result, "Panasonic установлен из интернета",
                                          equip_status), refresh_equip()),
            failed=lambda error: messagebox.showerror(
                APP_TITLE, "Не удалось скачать драйвер Panasonic:\n" + str(error)))

    def online_xerox():
        run_in_thread(
            "Установка пакетов Xerox…",
            lambda: privileged(["--apt-online", "sane-airscan|ipp-usb"]),
            lambda result: (handle_result(result,
                                          "Xerox: пакеты установлены из репозитория",
                                          equip_status), refresh_equip()))

    ttk.Button(online_buttons, text="Pantum (скачать)",
               command=online_pantum).pack(side="left")
    ttk.Button(online_buttons, text="Panasonic (скачать)",
               command=online_panasonic).pack(side="left", padx=6)
    ttk.Button(online_buttons, text="Xerox (репозиторий)",
               command=online_xerox).pack(side="left")

    csp_frame = ttk.LabelFrame(content, text="КриптоПро CSP", padding=8)
    csp_frame.pack(fill="x", pady=(6, 0))
    csp_buttons = ttk.Frame(csp_frame)
    csp_buttons.pack(fill="x")

    def install_csp():
        path = filedialog.askopenfilename(
            title="Выберите архив linux-amd64_deb.tgz или .deb КриптоПро",
            filetypes=[("Архив или пакет", "*.tgz *.tar.gz *.deb"),
                       ("Все файлы", "*")])
        if not path:
            return
        if path.lower().endswith(".deb"):
            command = ["--apt-install", path]
        else:
            command = ["--install-csp-archive", path]
        run_in_thread(
            "Установка КриптоПро…",
            lambda: privileged(command),
            lambda result: (handle_result(result, "КриптоПро установлен",
                                          equip_status), refresh_equip()))

    def check_readers():
        def work():
            result = run(["/opt/cprocsp/bin/amd64/csptest", "-card", "-enum"], timeout=30)
            return (result.stdout + result.stderr).strip() or "Считыватели не найдены"

        def done(text):
            equip_info.configure(state="normal")
            equip_info.delete("1.0", "end")
            equip_info.insert("end", text)
            equip_info.configure(state="disabled")

        run_in_thread("Проверка считывателей…", work, done)

    ttk.Button(csp_buttons, text="Установить КриптоПро (архив .tgz)…",
               command=install_csp).pack(side="left")
    ttk.Button(csp_buttons, text="Проверить считыватели",
               command=check_readers).pack(side="left", padx=6)

    gia_frame = ttk.LabelFrame(content, text="АРМ ГИА-11", padding=8)
    gia_frame.pack(fill="x", pady=(6, 0))
    gia_buttons = ttk.Frame(gia_frame)
    gia_buttons.pack(fill="x")

    def install_gia():
        path = filedialog.askopenfilename(
            title="Выберите пакет или архив АРМ ГИА-11 (.deb / .tgz)",
            filetypes=[("Пакет или архив", "*.deb *.tgz *.tar.gz"),
                       ("Все файлы", "*")])
        if not path:
            return
        if path.lower().endswith(".deb"):
            command = ["--apt-install", path]
        else:
            command = ["--install-archive", path]
        run_in_thread(
            "Установка АРМ ГИА-11…",
            lambda: privileged(command),
            lambda result: (handle_result(result, "АРМ ГИА-11 установлен",
                                          equip_status), refresh_equip()))

    def launch_gia():
        try:
            subprocess.Popen(["/opt/GIA11_PPE/GIA11_PPE", "--no-sandbox", "--disable-gpu"],
                             cwd="/opt/GIA11_PPE")
        except FileNotFoundError:
            messagebox.showerror(APP_TITLE, "АРМ ГИА-11 не установлен.")

    ttk.Button(gia_buttons, text="Установить АРМ ГИА (.deb/.tgz)…",
               command=install_gia).pack(side="left")
    ttk.Button(gia_buttons, text="Запустить АРМ ГИА",
               command=launch_gia).pack(side="left", padx=6)

    equip_status.pack(anchor="w", pady=(6, 0))

    # ----- вкладка «КЕГЭ»
    ttk.Label(kege_body, text="Программное обеспечение для КЕГЭ",
              font=("Sans", 12, "bold")).pack(anchor="w")

    kege_info = ttk.Frame(kege_body)
    kege_info.pack(fill="x", pady=(6, 4))
    kege_status = status_label(kege_body)
    kege_status.pack(anchor="w")

    def render_kege(items):
        for child in kege_info.winfo_children():
            child.destroy()
        half = (len(items) + 1) // 2
        for column, chunk in enumerate((items[:half], items[half:])):
            frame = ttk.Frame(kege_info)
            frame.grid(row=0, column=column, sticky="nw", padx=(0, 28))
            for row, (name, present) in enumerate(chunk):
                ttk.Label(frame, text=name + ":",
                          font=("Sans", 9)).grid(row=row, column=0, sticky="w")
                ttk.Label(frame, text=present if present else "нет",
                          font=("Sans", 9),
                          foreground="#1b6b1b" if present else "#b00020").grid(
                              row=row, column=1, sticky="w", padx=(6, 0))
        kege_info.columnconfigure(0, weight=1)
        kege_info.columnconfigure(1, weight=1)
        kege_status.configure(text="Проверено: " + time.strftime("%H:%M:%S"),
                              foreground="#1b6b1b")

    def refresh_kege():
        render_kege(kege_status_items())

    def check_kege():
        def work():
            items = kege_status_items()
            time.sleep(0.5)
            return items

        run_in_thread("Проверка компонентов…", work, render_kege, dialog=False)

    root.after(700, refresh_kege)

    def update_progress(text):
        root.after(0, lambda: open_progress(text))

    def install_all_kege():
        apt_todo, apt_skip, store_todo, store_skip = plan_kege_install()
        if not apt_todo and not store_todo:
            refresh_kege()
            messagebox.showinfo(APP_TITLE,
                                "Всё уже установлено, ставить нечего.")
            return
        parts = ["Будет установлено:"]
        if apt_todo:
            parts.append("• из репозиториев: %d пакет(ов)" % len(apt_todo))
        if store_todo:
            parts.append("• из магазина: " +
                         ", ".join(title for _, _, title in store_todo))
        skipped = len(apt_skip) + len(store_skip)
        if skipped:
            parts.append("")
            parts.append("Уже установлено (пропускаю, качать заново не буду): %d"
                         % skipped)
        parts.append("")
        parts.append("Продолжить?")
        if not messagebox.askyesno(APP_TITLE, "\n".join(parts)):
            return

        def work():
            errors = []
            if apt_todo:
                update_progress("Установка пакетов из репозиториев…")
                result = privileged(["--apt-online", "|".join(apt_todo)])
                if result.returncode != 0:
                    detail = (result.stdout or result.stderr or "").strip()
                    errors.append("пакеты из репозиториев: " + detail[-300:])
            for url, filename, title in store_todo:
                update_progress("Скачивание и установка: %s…" % title)
                try:
                    path = fetch_package(url, filename)
                except Exception as error:  # noqa: BLE001
                    errors.append("%s — скачать не удалось: %s" % (title, error))
                    continue
                try:
                    installed = privileged(["--apt-install", path])
                finally:
                    shutil.rmtree(os.path.dirname(path), ignore_errors=True)
                if installed.returncode != 0:
                    detail = (installed.stdout or installed.stderr or "").strip()
                    errors.append("%s: %s" % (title, detail[-200:]))
            return errors, skipped

        def done(payload):
            errors, already = payload
            refresh_kege()
            if errors:
                messagebox.showerror(
                    APP_TITLE,
                    "Не всё установилось:\n\n" + "\n".join(errors[:8]) +
                    "\n\nПовторите кнопкой «Установить всё» — уже "
                    "установленное будет пропущено.")
            else:
                messagebox.showinfo(
                    APP_TITLE,
                    "Готово.\nУстановлено сейчас: %d.\nУже было установлено: %d."
                    % (len(apt_todo) + len(store_todo), already))

        def failed(error):
            refresh_kege()
            messagebox.showerror(APP_TITLE, "Установка прервана:\n" + str(error))

        run_in_thread("Установка всех программ КЕГЭ…", work, done, failed=failed)

    all_frame = ttk.LabelFrame(kege_body, text="Установить всё сразу", padding=8)
    all_frame.pack(fill="x", pady=(6, 0))
    ttk.Label(all_frame,
              text="Один клик: программы из репозиториев и из магазина Astra "
                   "(Code::Blocks, Dev-C++, Foxit, PyCharm, R7-Office). "
                   "Уже установленное и актуальное пропускается — заново не "
                   "скачивается. Отдельные кнопки ниже нужны только для добора.",
              wraplength=800, foreground="#444444").pack(anchor="w")
    ttk.Button(all_frame, text="Установить всё",
               command=install_all_kege).pack(anchor="w", pady=(6, 0))

    env_frame = ttk.LabelFrame(kege_body, text="Среды программирования", padding=8)
    env_frame.pack(fill="x", pady=(6, 0))
    ttk.Label(env_frame,
              text="Python 3, G++, GDB, Java (JDK 17), Code::Blocks, "
                   "Dev-C++, Free Pascal.",
              wraplength=780, foreground="#444444").pack(anchor="w")

    def install_python():
        run_in_thread(
            "Установка Python 3…",
            lambda: privileged(["--apt-online", "python3"]),
            lambda result: (handle_result(result, "Python 3 установлен", kege_status),
                            refresh_kege()))

    def install_gpp():
        run_in_thread(
            "Установка G++…",
            lambda: privileged(["--apt-online", "g++"]),
            lambda result: (handle_result(result, "G++ установлен", kege_status),
                            refresh_kege()))

    def install_gdb():
        run_in_thread(
            "Установка GDB…",
            lambda: privileged(["--apt-online", "gdb"]),
            lambda result: (handle_result(result, "GDB установлен", kege_status),
                            refresh_kege()))

    def install_java():
        run_in_thread(
            "Установка Java (JDK 17)…",
            lambda: privileged(["--apt-online", "openjdk-17-jdk"]),
            lambda result: (handle_result(result, "Java (JDK 17) установлен",
                                          kege_status), refresh_kege()))

    def install_codeblocks():
        run_in_thread(
            "Скачивание и установка Code::Blocks (8 МБ)…",
            install_from_store(CODEBLOCKS_URL, "codeblocks.deb"),
            lambda result: (handle_result(result, "Code::Blocks установлен",
                                          kege_status), refresh_kege()),
            failed=lambda error: messagebox.showerror(
                APP_TITLE, "Не удалось установить Code::Blocks:\n" + str(error)))

    def install_devcpp():
        run_in_thread(
            "Скачивание и установка Dev-C++…",
            install_from_store(DEVCPP_URL, "devcpp.deb"),
            lambda result: (handle_result(result, "Dev-C++ установлен",
                                          kege_status), refresh_kege()),
            failed=lambda error: messagebox.showerror(
                APP_TITLE, "Не удалось установить Dev-C++:\n" + str(error)))

    def install_fpc():
        run_in_thread(
            "Установка Free Pascal…",
            lambda: privileged(["--apt-online", "fpc"]),
            lambda result: (handle_result(result, "Free Pascal установлен",
                                          kege_status), refresh_kege()))

    env_buttons = ttk.Frame(env_frame)
    env_buttons.pack(fill="x", pady=(6, 0))
    ttk.Button(env_buttons, text="Установить Python 3",
               command=install_python).pack(side="left")
    ttk.Button(env_buttons, text="Установить G++",
               command=install_gpp).pack(side="left", padx=6)
    ttk.Button(env_buttons, text="Установить GDB",
               command=install_gdb).pack(side="left")
    ttk.Button(env_buttons, text="Установить Java (JDK)",
               command=install_java).pack(side="left", padx=6)

    env_buttons2 = ttk.Frame(env_frame)
    env_buttons2.pack(fill="x", pady=(6, 0))
    ttk.Button(env_buttons2, text="Установить Code::Blocks",
               command=install_codeblocks).pack(side="left")
    ttk.Button(env_buttons2, text="Установить Dev-C++",
               command=install_devcpp).pack(side="left", padx=6)
    ttk.Button(env_buttons2, text="Установить Free Pascal",
               command=install_fpc).pack(side="left")

    def install_pycharm():
        run_in_thread(
            "Скачивание и установка PyCharm (442 МБ)…",
            install_from_store(PYCHARM_URL, "pycharm.deb"),
            lambda result: (handle_result(result, "PyCharm установлен", kege_status),
                            refresh_kege()),
            failed=lambda error: messagebox.showerror(
                APP_TITLE, "Не удалось установить PyCharm:\n" + str(error)))

    env_buttons3 = ttk.Frame(env_frame)
    env_buttons3.pack(fill="x", pady=(6, 0))
    ttk.Button(env_buttons3, text="Установить PyCharm",
               command=install_pycharm).pack(side="left")
    ttk.Label(env_frame,
              text="Code::Blocks, Dev-C++, PyCharm, R7-Office и Foxit Reader "
                   "скачиваются из магазина easyastra.ru — в репозиториях Astra "
                   "этих пакетов нет.",
              wraplength=780, foreground="#8a6d00").pack(anchor="w", pady=(6, 0))

    text_frame = ttk.LabelFrame(kege_body, text="Текстовые редакторы", padding=8)
    text_frame.pack(fill="x", pady=(6, 0))
    ttk.Label(text_frame, text="Kate и Gedit — для работы с текстовыми файлами.",
              wraplength=780, foreground="#444444").pack(anchor="w")

    def install_kate():
        run_in_thread(
            "Установка Kate…",
            lambda: privileged(["--apt-online", "kate"]),
            lambda result: (handle_result(result, "Kate установлен", kege_status),
                            refresh_kege()))

    def install_gedit():
        run_in_thread(
            "Установка Gedit…",
            lambda: privileged(["--apt-online", "gedit"]),
            lambda result: (handle_result(result, "Gedit установлен", kege_status),
                            refresh_kege()))

    text_buttons = ttk.Frame(text_frame)
    text_buttons.pack(fill="x", pady=(6, 0))
    ttk.Button(text_buttons, text="Установить Kate",
               command=install_kate).pack(side="left")
    ttk.Button(text_buttons, text="Установить Gedit",
               command=install_gedit).pack(side="left", padx=6)

    graphics_frame = ttk.LabelFrame(kege_body, text="Графические редакторы", padding=8)
    graphics_frame.pack(fill="x", pady=(6, 0))
    ttk.Label(graphics_frame, text="GIMP, Inkscape, KolourPaint.",
              wraplength=780, foreground="#444444").pack(anchor="w")

    def install_gimp():
        run_in_thread(
            "Установка GIMP…",
            lambda: privileged(["--apt-online", "gimp"]),
            lambda result: (handle_result(result, "GIMP установлен", kege_status),
                            refresh_kege()))

    def install_inkscape():
        run_in_thread(
            "Установка Inkscape…",
            lambda: privileged(["--apt-online", "inkscape"]),
            lambda result: (handle_result(result, "Inkscape установлен", kege_status),
                            refresh_kege()))

    def install_kolourpaint():
        run_in_thread(
            "Установка KolourPaint…",
            lambda: privileged(["--apt-online", "kolourpaint"]),
            lambda result: (handle_result(result, "KolourPaint установлен", kege_status),
                            refresh_kege()))

    graphics_buttons = ttk.Frame(graphics_frame)
    graphics_buttons.pack(fill="x", pady=(6, 0))
    ttk.Button(graphics_buttons, text="Установить GIMP",
               command=install_gimp).pack(side="left")
    ttk.Button(graphics_buttons, text="Установить Inkscape",
               command=install_inkscape).pack(side="left", padx=6)
    ttk.Button(graphics_buttons, text="Установить KolourPaint",
               command=install_kolourpaint).pack(side="left")

    archive_frame = ttk.LabelFrame(kege_body, text="Архиваторы", padding=8)
    archive_frame.pack(fill="x", pady=(6, 0))
    ttk.Label(archive_frame, text="7-Zip, Ark, zip, unzip.",
              wraplength=780, foreground="#444444").pack(anchor="w")

    def install_7zip():
        run_in_thread(
            "Установка 7-Zip…",
            lambda: privileged(["--apt-online", "p7zip-full"]),
            lambda result: (handle_result(result, "7-Zip установлен", kege_status),
                            refresh_kege()))

    def install_ark():
        run_in_thread(
            "Установка Ark…",
            lambda: privileged(["--apt-online", "ark"]),
            lambda result: (handle_result(result, "Ark установлен", kege_status),
                            refresh_kege()))

    def install_zip():
        run_in_thread(
            "Установка zip…",
            lambda: privileged(["--apt-online", "zip"]),
            lambda result: (handle_result(result, "zip установлен", kege_status),
                            refresh_kege()))

    def install_unzip():
        run_in_thread(
            "Установка unzip…",
            lambda: privileged(["--apt-online", "unzip"]),
            lambda result: (handle_result(result, "unzip установлен", kege_status),
                            refresh_kege()))

    archive_buttons = ttk.Frame(archive_frame)
    archive_buttons.pack(fill="x", pady=(6, 0))
    ttk.Button(archive_buttons, text="Установить 7-Zip",
               command=install_7zip).pack(side="left")
    ttk.Button(archive_buttons, text="Установить Ark",
               command=install_ark).pack(side="left", padx=6)
    ttk.Button(archive_buttons, text="Установить zip",
               command=install_zip).pack(side="left")
    ttk.Button(archive_buttons, text="Установить unzip",
               command=install_unzip).pack(side="left", padx=6)

    files_frame = ttk.LabelFrame(kege_body, text="Файловые менеджеры", padding=8)
    files_frame.pack(fill="x", pady=(6, 0))
    ttk.Label(files_frame, text="Nautilus, Caja, Midnight Commander.",
              wraplength=780, foreground="#444444").pack(anchor="w")

    def install_nautilus():
        run_in_thread(
            "Установка Nautilus…",
            lambda: privileged(["--apt-online", "nautilus"]),
            lambda result: (handle_result(result, "Nautilus установлен", kege_status),
                            refresh_kege()))

    def install_caja():
        run_in_thread(
            "Установка Caja…",
            lambda: privileged(["--apt-online", "caja"]),
            lambda result: (handle_result(result, "Caja установлен", kege_status),
                            refresh_kege()))

    def install_mc():
        run_in_thread(
            "Установка Midnight Commander…",
            lambda: privileged(["--apt-online", "mc"]),
            lambda result: (handle_result(result, "Midnight Commander установлен",
                                          kege_status), refresh_kege()))

    files_buttons = ttk.Frame(files_frame)
    files_buttons.pack(fill="x", pady=(6, 0))
    ttk.Button(files_buttons, text="Установить Nautilus",
               command=install_nautilus).pack(side="left")
    ttk.Button(files_buttons, text="Установить Caja",
               command=install_caja).pack(side="left", padx=6)
    ttk.Button(files_buttons, text="Установить MC",
               command=install_mc).pack(side="left")

    office_frame = ttk.LabelFrame(kege_body, text="Офисные программы", padding=8)
    office_frame.pack(fill="x", pady=(6, 0))
    ttk.Label(office_frame,
              text="LibreOffice (Writer, Calc, Impress) и PDF-просмотрщик "
                   "для работы с документами на экзамене.",
              wraplength=780, foreground="#444444").pack(anchor="w")

    def install_office():
        names = ["libreoffice", "libreoffice-writer", "libreoffice-calc",
                 "libreoffice-impress"]
        run_in_thread(
            "Установка LibreOffice…",
            lambda: privileged(["--apt-online", "|".join(names)]),
            lambda result: (handle_result(result, "Офисные программы установлены",
                                          kege_status), refresh_kege()))

    def install_r7():
        run_in_thread(
            "Скачивание и установка R7-Office (458 МБ)…",
            install_from_store(R7OFFICE_URL, "r7-office.deb"),
            lambda result: (handle_result(result, "R7-Office установлен",
                                          kege_status), refresh_kege()),
            failed=lambda error: messagebox.showerror(
                APP_TITLE, "Не удалось установить R7-Office:\n" + str(error)))

    ttk.Button(office_frame, text="Установить офисные программы (LibreOffice)",
               command=install_office).pack(anchor="w", pady=(6, 0))
    ttk.Button(office_frame, text="Установить альтернативу (R7-Office)",
               command=install_r7).pack(anchor="w", pady=(6, 0))

    def install_okular():
        run_in_thread(
            "Установка Okular…",
            lambda: privileged(["--apt-online", "okular"]),
            lambda result: (handle_result(result, "Okular установлен", kege_status),
                            refresh_kege()))

    def install_foxit():
        run_in_thread(
            "Скачивание и установка Foxit Reader…",
            install_from_store(FOXIT_URL, "foxitreader.deb"),
            lambda result: (handle_result(result, "Foxit Reader установлен",
                                          kege_status), refresh_kege()),
            failed=lambda error: messagebox.showerror(
                APP_TITLE, "Не удалось установить Foxit Reader:\n" + str(error)))

    def install_pdfarranger():
        run_in_thread(
            "Установка PDF Arranger…",
            lambda: privileged(["--apt-online", "pdfarranger"]),
            lambda result: (handle_result(result, "PDF Arranger установлен",
                                          kege_status), refresh_kege()))

    def install_qpdf():
        run_in_thread(
            "Установка qpdf…",
            lambda: privileged(["--apt-online", "qpdf"]),
            lambda result: (handle_result(result, "qpdf установлен", kege_status),
                            refresh_kege()))

    pdf_buttons = ttk.Frame(office_frame)
    pdf_buttons.pack(fill="x", pady=(6, 0))
    ttk.Button(pdf_buttons, text="Установить Okular",
               command=install_okular).pack(side="left")
    ttk.Button(pdf_buttons, text="Установить Foxit Reader",
               command=install_foxit).pack(side="left", padx=6)

    pdf_buttons2 = ttk.Frame(office_frame)
    pdf_buttons2.pack(fill="x", pady=(6, 0))
    ttk.Button(pdf_buttons2, text="Установить PDF Arranger",
               command=install_pdfarranger).pack(side="left")
    ttk.Button(pdf_buttons2, text="Установить qpdf",
               command=install_qpdf).pack(side="left", padx=6)

    ttk.Button(kege_body, text="Проверить компоненты",
               command=check_kege).pack(anchor="w", pady=(6, 0))

    # ----- вкладка «Фикс»
    ttk.Label(fix_body, text="Исправление типовых проблем",
              font=("Sans", 12, "bold")).pack(anchor="w")

    time_frame = ttk.LabelFrame(fix_body, text="Время и дата (polkit)", padding=8)
    time_frame.pack(fill="x", pady=(6, 0))
    ttk.Label(time_frame,
              text="Если при смене даты/времени появляется «Ошибка авторизации», "
                   "кнопка выдаёт права текущему пользователю.",
              wraplength=780, foreground="#444444").pack(anchor="w")
    time_info = tk.Text(time_frame, height=2, wrap="word", font=("Monospace", 9),
                        state="disabled", background="#f7f7f7")
    time_info.pack(fill="x", pady=(6, 0))
    time_status = status_label(time_frame)
    time_status.pack(anchor="w", pady=(4, 0))

    def refresh_time():
        time_info.configure(state="normal")
        time_info.delete("1.0", "end")
        time_info.insert("end", timedate_status_text())
        time_info.configure(state="disabled")

    root.after(700, refresh_time)

    def fix_time():
        run_in_thread(
            "Исправление прав на время…",
            lambda: privileged(["--fix-timepolkit"]),
            lambda result: (handle_result(result, "Права на время выданы", time_status),
                            refresh_time()))

    ttk.Button(time_frame, text="Исправить права на время",
               command=fix_time).pack(anchor="w", pady=(6, 0))

    polkit_frame = ttk.LabelFrame(fix_body, text="Права polkit (сеть)", padding=8)
    polkit_frame.pack(fill="x", pady=(6, 0))
    ttk.Label(polkit_frame,
              text="Если при сохранении сетевых настроек появляется ошибка polkit "
                   "(«Не авторизован»), кнопка выдаёт права текущему пользователю.",
              wraplength=780, foreground="#444444").pack(anchor="w")

    polkit_info = tk.Text(polkit_frame, height=3, wrap="word", font=("Monospace", 9),
                          state="disabled", background="#f7f7f7")
    polkit_info.pack(fill="x", pady=(6, 0))
    polkit_status = status_label(polkit_frame)
    polkit_status.pack(anchor="w", pady=(4, 0))

    def refresh_polkit():
        polkit_info.configure(state="normal")
        polkit_info.delete("1.0", "end")
        polkit_info.insert("end", polkit_status_text())
        polkit_info.configure(state="disabled")

    root.after(700, refresh_polkit)

    def fix_polkit():
        run_in_thread(
            "Исправление прав polkit…",
            lambda: privileged(["--fix-polkit"]),
            lambda result: (handle_result(result, "Права polkit выданы", polkit_status),
                            refresh_polkit()))

    ttk.Button(polkit_frame, text="Исправить права polkit (сеть)",
               command=fix_polkit).pack(anchor="w", pady=(6, 0))

    repos_frame = ttk.LabelFrame(fix_body, text="Репозитории apt", padding=8)
    repos_frame.pack(fill="x", pady=(6, 0))
    ttk.Label(repos_frame,
              text="Часто репозитории закомментированы и доступен только диск. "
                   "Кнопка включает сетевые репозитории Astra и обновляет списки.",
              wraplength=780, foreground="#444444").pack(anchor="w")

    repos_info = tk.Text(repos_frame, height=5, wrap="word", font=("Monospace", 9),
                         state="disabled", background="#f7f7f7")
    repos_info.pack(fill="x", pady=(6, 0))
    repos_status = status_label(repos_frame)
    repos_status.pack(anchor="w", pady=(4, 0))

    def refresh_repos():
        repos_info.configure(state="normal")
        repos_info.delete("1.0", "end")
        repos_info.insert("end", apt_repos_text())
        repos_info.configure(state="disabled")

    root.after(700, refresh_repos)

    def fix_repos():
        run_in_thread(
            "Исправление репозиториев…",
            lambda: privileged(["--fix-repos"]),
            lambda result: (handle_result(result, "Репозитории включены", repos_status),
                            refresh_repos()))

    ttk.Button(repos_frame, text="Исправить репозитории (включить сетевые)",
               command=fix_repos).pack(anchor="w", pady=(6, 0))

    mirror_frame = ttk.LabelFrame(fix_body, text="Локальный сервер (зеркало)", padding=8)
    mirror_frame.pack(fill="x", pady=(6, 0))
    ttk.Label(mirror_frame,
              text="Если в сети есть сервер ppe-mirror, программы и пакеты apt "
                   "качаются с него, а не из интернета. Настройки — в "
                   "/etc/ppe-hostname.conf.",
              wraplength=780, foreground="#444444").pack(anchor="w")
    mirror_info = tk.Text(mirror_frame, height=6, wrap="word",
                          font=("Monospace", 9), state="disabled",
                          background="#f7f7f7")
    mirror_info.pack(fill="x", pady=(6, 0))
    mirror_note = status_label(mirror_frame)
    mirror_note.pack(anchor="w", pady=(4, 0))

    def refresh_mirror(probe=False):
        mirror_info.configure(state="normal")
        mirror_info.delete("1.0", "end")
        mirror_info.insert("end", mirror_status(probe=probe))
        mirror_info.configure(state="disabled")

    root.after(900, lambda: refresh_mirror(probe=True))

    def check_mirror():
        run_in_thread(
            "Проверка локального сервера…",
            lambda: mirror_status(probe=True),
            lambda text: (refresh_mirror(), mirror_note.configure(
                text="Проверка выполнена", foreground="#1b6b1b")))

    def use_local_apt():
        run_in_thread(
            "Переключение apt на локальный репозиторий…",
            lambda: privileged(["--set-local-apt"]),
            lambda result: (handle_result(result, "apt переключён на локальное "
                                                  "зеркало", mirror_note),
                            refresh_mirror()))

    def use_internet_apt():
        run_in_thread(
            "Возврат apt к интернет-репозиториям…",
            lambda: privileged(["--unset-local-apt"]),
            lambda result: (handle_result(result, "apt вернулся к интернет-"
                                                  "репозиториям", mirror_note),
                            refresh_mirror()))

    def server_command():
        setup = ("curl -fsSL https://raw.githubusercontent.com/vsnake34/GIA11/"
                 "main/tools/make-mirror.sh | sudo bash")
        check = setup + " -s -- --check"
        window = tk.Toplevel(root)
        window.title("Настройка сервера зеркала")
        window.transient(root)
        window.geometry("780x320")
        frame = ttk.Frame(window, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame,
                  text="Выполните на сервере (Astra/Debian или WSL) одну строку. "
                       "Скрипт сам поставит nginx и apt-mirror, скачает индексы, "
                       "вылечит их при необходимости, настроит nginx, соберёт "
                       "манифест и покажет отчёт «[ ok ] / [ !! ]».",
                  wraplength=730, foreground="#444444",
                  justify="left").pack(anchor="w")
        box = tk.Text(frame, height=5, wrap="word", font=("Monospace", 9))
        box.insert("end", "# полная настройка и лечение\n" + setup +
                   "\n\n# только проверка, ничего не менять\n" + check)
        box.pack(fill="x", pady=(8, 6))

        def copy_setup():
            window.clipboard_clear()
            window.clipboard_append(setup)
            note = ttk.Label(frame, text="Команда скопирована в буфер обмена",
                             foreground="#1b6b1b")
            note.pack(anchor="w")

        ttk.Button(frame, text="Скопировать команду",
                   command=copy_setup).pack(anchor="w", pady=(0, 8))
        ttk.Label(frame,
                  text="После этого на этой АРМ: впишите IP сервера выше → "
                       "«Прописать ppe-mirror» → «apt → локальное зеркало» → "
                       "«Обновить списки apt» → «Проверить».",
                  wraplength=730, foreground="#444444",
                  justify="left").pack(anchor="w")
        ttk.Button(frame, text="Закрыть",
                   command=window.destroy).pack(anchor="e", pady=(8, 0))

    def update_apt_lists():
        def work():
            result = privileged(["--apt-update"])
            return (result.returncode,
                    (result.stdout or result.stderr or "").strip())

        def done(pair):
            code, text = pair
            body = text.replace("OK\t", "", 1).strip()
            mirror_info.configure(state="normal")
            mirror_info.delete("1.0", "end")
            mirror_info.insert("end", "apt-get update:\n" + (body or "нет вывода"))
            mirror_info.configure(state="disabled")
            problems = [mark for mark in ("W:", "E:", "Ошб:", "Err:",
                                          "Не удалось получить")
                        if mark in body]
            if code == 0 and not problems:
                mirror_note.configure(text="Списки apt обновлены",
                                      foreground="#1b6b1b")
            elif code == 0:
                mirror_note.configure(text="Списки обновлены с ошибками "
                                           "(см. вывод выше)",
                                      foreground="#8a6d00")
            elif code in (126, 127):
                mirror_note.configure(text="Ввод пароля отменён",
                                      foreground="#8a6d00")
            else:
                mirror_note.configure(text="apt-get update: ошибка",
                                      foreground="#b00020")

        run_in_thread("Обновление списков apt…", work, done)

    hosts_row = ttk.Frame(mirror_frame)
    hosts_row.pack(fill="x", pady=(6, 0))
    ttk.Label(hosts_row,
              text="IP сервера в локальной сети:").pack(side="left")
    hosts_entry = ttk.Entry(hosts_row, width=17, font=("Monospace", 9))
    hosts_entry.pack(side="left", padx=6)
    known_host = mirror_host_entry()
    if known_host:
        hosts_entry.insert(0, known_host)

    def write_hosts():
        run_in_thread(
            "Запись ppe-mirror в /etc/hosts…",
            lambda: privileged(["--mirror-host", hosts_entry.get().strip()]),
            lambda result: (handle_result(result,
                                          "ppe-mirror прописан в /etc/hosts",
                                          mirror_note),
                            refresh_mirror()))

    def remove_hosts():
        run_in_thread(
            "Удаление записи ppe-mirror из /etc/hosts…",
            lambda: privileged(["--mirror-host-off"]),
            lambda result: (handle_result(result, "Запись ppe-mirror удалена",
                                          mirror_note),
                            refresh_mirror()))

    ttk.Button(hosts_row, text="Прописать ppe-mirror",
               command=write_hosts).pack(side="left")
    ttk.Button(hosts_row, text="Убрать",
               command=remove_hosts).pack(side="left", padx=6)

    mirror_buttons = ttk.Frame(mirror_frame)
    mirror_buttons.pack(fill="x", pady=(6, 0))
    ttk.Button(mirror_buttons, text="Проверить",
               command=check_mirror).pack(side="left")
    ttk.Button(mirror_buttons, text="Обновить списки apt",
               command=update_apt_lists).pack(side="left", padx=6)
    ttk.Button(mirror_buttons, text="Команда для сервера",
               command=server_command).pack(side="left")
    ttk.Button(mirror_buttons, text="apt → локальное зеркало",
               command=use_local_apt).pack(side="left", padx=6)
    ttk.Button(mirror_buttons, text="apt → интернет",
               command=use_internet_apt).pack(side="left")

    packages_frame = ttk.LabelFrame(fix_body, text="Доступность пакетов", padding=8)
    packages_frame.pack(fill="x", pady=(6, 0))
    ttk.Label(packages_frame,
              text="Показывает, видит ли apt нужные пакеты после обновления репозиториев.",
              wraplength=780, foreground="#444444").pack(anchor="w")
    packages_info = tk.Text(packages_frame, height=8, wrap="word",
                            font=("Monospace", 9), state="disabled",
                            background="#f7f7f7")
    packages_info.pack(fill="x", pady=(6, 0))

    def check_packages():
        def work():
            return packages_availability_text()

        def done(text):
            packages_info.configure(state="normal")
            packages_info.delete("1.0", "end")
            packages_info.insert("end", text)
            packages_info.configure(state="disabled")

        run_in_thread("Проверка пакетов…", work, done)

    ttk.Button(packages_frame, text="Проверить доступность пакетов",
               command=check_packages).pack(anchor="w", pady=(6, 0))

    dpkg_frame = ttk.LabelFrame(fix_body, text="Пакетный менеджер (dpkg)", padding=8)
    dpkg_frame.pack(fill="x", pady=(6, 0))
    ttk.Label(dpkg_frame,
              text="Помогает при ошибках dpkg/apt: прерванная установка, "
                   "ненастроенные пакеты, зависимости.",
              wraplength=780, foreground="#444444").pack(anchor="w")

    dpkg_info = tk.Text(dpkg_frame, height=7, wrap="word", font=("Monospace", 9),
                        state="disabled", background="#f7f7f7")
    dpkg_info.pack(fill="x", pady=(6, 0))
    dpkg_status = status_label(dpkg_frame)
    dpkg_status.pack(anchor="w", pady=(4, 0))

    def refresh_dpkg():
        dpkg_info.configure(state="normal")
        dpkg_info.delete("1.0", "end")
        dpkg_info.insert("end", dpkg_status_text())
        dpkg_info.configure(state="disabled")

    root.after(800, refresh_dpkg)

    def fix_dpkg():
        run_in_thread(
            "Исправление dpkg…",
            lambda: privileged(["--fix-dpkg"]),
            lambda result: (handle_result(result, "dpkg исправлен", dpkg_status),
                            refresh_dpkg()))

    ttk.Button(dpkg_frame, text="Починить dpkg",
               command=fix_dpkg).pack(anchor="w", pady=(6, 0))

    touch_frame = ttk.LabelFrame(fix_body, text="Тачпад (Гравитон Н15И)", padding=8)
    touch_frame.pack(fill="x", pady=(6, 0))
    ttk.Label(touch_frame,
              text="Исправляет перепутанные кнопки и тапы тачпада ALPS 0911:5288 "
                   "и сохраняет настройки после перезагрузки.",
              wraplength=780, foreground="#444444").pack(anchor="w")
    touch_buttons = ttk.Frame(touch_frame)
    touch_buttons.pack(fill="x", pady=(6, 0))

    def fix_touchpad():
        def work():
            ok, message = apply_touchpad_user()
            if not ok:
                raise RuntimeError(message)
            return privileged(["--touchpad-persist"]), message

        def done(payload):
            result, message = payload
            handle_result(result, "Тачпад исправлен (%s), настройки сохранены" % message,
                          touch_status)

        run_in_thread("Исправление тачпада…", work, done)

    ttk.Button(touch_buttons, text="Исправить тачпад",
               command=fix_touchpad).pack(side="left")
    touch_status = status_label(fix_body)
    touch_status.pack(anchor="w", pady=(6, 0))

    # ----- вкладка «Прокси»
    tab_proxy = ttk.Frame(notebook, padding=12)
    ttk.Label(tab_proxy, text="Прокси-сервер ЕСПД",
              font=("Sans", 12, "bold")).pack(anchor="w")
    ttk.Label(tab_proxy,
              text="Адрес зависит от региона: 10.0.<код региона>.52, порт 3128. "
                   "Выберите регион — адрес подставится автоматически.",
              wraplength=700, foreground="#444444").pack(anchor="w", pady=(4, 8))

    proxy_form = ttk.Frame(tab_proxy)
    proxy_form.pack(fill="x")
    ttk.Label(proxy_form, text="Регион:").grid(row=0, column=0, sticky="w", pady=3)
    region_values = ["— вручную —"] + ["%d — %s" % (code, name) for code, name in REGIONS]
    region_combo = ttk.Combobox(proxy_form, values=region_values, width=48, state="readonly")
    region_combo.grid(row=0, column=1, columnspan=3, sticky="w", padx=8)
    region_combo.set(region_values[0])

    ttk.Label(proxy_form, text="Сервер:").grid(row=1, column=0, sticky="w", pady=3)
    proxy_host = ttk.Entry(proxy_form, width=20, font=("Monospace", 10))
    proxy_host.grid(row=1, column=1, sticky="w", padx=8)
    ttk.Label(proxy_form, text="Порт:").grid(row=1, column=2, sticky="w")
    proxy_port = ttk.Entry(proxy_form, width=8, font=("Monospace", 10))
    proxy_port.grid(row=1, column=3, sticky="w", padx=8)
    proxy_port.insert(0, "3128")

    ttk.Label(proxy_form, text="Исключения:").grid(row=2, column=0, sticky="nw", pady=3)
    proxy_bypass = tk.Text(proxy_form, height=3, width=60, font=("Monospace", 9))
    proxy_bypass.grid(row=2, column=1, columnspan=3, sticky="we", padx=8, pady=3)
    proxy_bypass.insert("1.0", BYPASS_DEFAULT)

    def region_selected(_event=None):
        value = region_combo.get()
        if value and value[0].isdigit():
            code = int(value.split(" ")[0])
            proxy_host.delete(0, "end")
            proxy_host.insert(0, proxy_host_for_region(code))

    region_combo.bind("<<ComboboxSelected>>", region_selected)

    proxy_status = status_label(tab_proxy)
    proxy_status.pack(anchor="w", pady=(8, 0))
    proxy_buttons = ttk.Frame(tab_proxy)
    proxy_buttons.pack(fill="x", pady=(8, 0))

    def apply_proxy():
        host = proxy_host.get().strip()
        port = proxy_port.get().strip()
        bypass = proxy_bypass.get("1.0", "end").strip().replace("\n", ",")
        if not host or not port.isdigit():
            messagebox.showerror(APP_TITLE, "Укажите адрес и порт прокси.")
            return
        if not messagebox.askyesno(APP_TITLE, "Включить прокси %s:%s?" % (host, port)):
            return
        errors = apply_proxy_user(host, port, bypass)
        result = privileged(["--env-proxy", "%s|%s|%s" % (host, port, bypass)])
        if result.returncode != 0:
            proxy_status.configure(text="Ошибка записи /etc/environment: " +
                                        (result.stdout or result.stderr).strip(),
                                   foreground="#b00020")
            return
        profiles = apply_firefox_proxy(host, port, bypass)
        message = "Прокси включён: %s:%s" % (host, port)
        if profiles:
            message += "; Firefox: настроен"
        else:
            message += "; Firefox: профили не найдены"
        proxy_status.configure(text=message, foreground="#1b6b1b")
        if errors:
            proxy_status.configure(text=proxy_status.cget("text") + " (частично)")

    def disable_proxy():
        disable_proxy_user()
        privileged(["--env-proxy-off"])
        profiles = apply_firefox_proxy("", "", "", enabled=False)
        message = "Прокси отключён"
        if profiles:
            message += "; Firefox: отключён"
        proxy_status.configure(text=message, foreground="#1b6b1b")

    ttk.Button(proxy_buttons, text="Применить прокси", command=apply_proxy).pack(side="left")
    ttk.Button(proxy_buttons, text="Отключить прокси", command=disable_proxy).pack(side="left", padx=8)
    ttk.Label(tab_proxy,
              text="Прокси применяется в системе и в профилях Firefox (prefs.js). "
                   "Если Firefox открыт, перезапустите его — он сохранит настройки при выходе.",
              wraplength=700, foreground="#8a6d00").pack(anchor="w", pady=(8, 0))

    # ----- вкладка «Сертификат»
    tab_cert = ttk.Frame(notebook, padding=12)
    ttk.Label(tab_cert, text="Корневой сертификат ЕСПД",
              font=("Sans", 12, "bold")).pack(anchor="w")
    ttk.Label(tab_cert,
              text="Устанавливается в системное хранилище и в NSS "
                   "(Chromium/Electron/АРМ ППЭ, Firefox).",
              wraplength=700, foreground="#444444").pack(anchor="w", pady=(4, 8))
    cert_url = ttk.Entry(tab_cert, font=("Monospace", 9))
    cert_url.pack(fill="x", pady=(0, 6))
    cert_url.insert(0, CERT_URL)
    cert_info = tk.Text(tab_cert, height=7, wrap="word", font=("Monospace", 9),
                        state="disabled", background="#f7f7f7")
    cert_info.pack(fill="both", expand=True)
    cert_status = status_label(tab_cert)
    cert_status.pack(anchor="w", pady=(6, 0))
    cert_buttons = ttk.Frame(tab_cert)
    cert_buttons.pack(fill="x", pady=(8, 0))
    state = {"path": None}

    def show_info(text):
        cert_info.configure(state="normal")
        cert_info.delete("1.0", "end")
        cert_info.insert("end", text)
        cert_info.configure(state="disabled")

    def download():
        url = cert_url.get().strip()

        def work():
            last_error = None
            for attempt, direct in [(1, True), (2, False)]:
                try:
                    fd, path = tempfile.mkstemp(prefix="espd-ca-", suffix=".crt")
                    os.close(fd)
                    download_certificate(url, path, timeout=15, direct=direct)
                    return path
                except Exception as error:  # noqa: BLE001
                    last_error = error
                    time.sleep(1)
            raise RuntimeError(str(last_error))

        def done(path):
            state["path"] = path
            show_info(cert_subject(path) or "Сертификат загружен")
            cert_status.configure(text="Сертификат загружен", foreground="#1b6b1b")

        def failed(error):
            try:
                builtin = builtin_certificate()
                state["path"] = builtin
                show_info(cert_subject(builtin) + "\n\n(встроенный сертификат)")
                cert_status.configure(
                    text="Сеть недоступна (%s) — используется встроенный сертификат" % error,
                    foreground="#8a6d00")
                return
            except Exception:  # noqa: BLE001
                pass
            installed = "/usr/local/share/ca-certificates/espd-ca.crt"
            if os.path.exists(installed) and messagebox.askyesno(
                    APP_TITLE,
                    "Скачать не удалось (%s).\n\n"
                    "Использовать уже установленный в системе сертификат?" % error):
                state["path"] = installed
                show_info(cert_subject(installed))
                cert_status.configure(text="Используется установленный сертификат",
                                      foreground="#8a6d00")
                return
            messagebox.showerror(APP_TITLE,
                                 "Не удалось скачать сертификат:\n" + str(error))

        run_in_thread("Скачивание сертификата…", work, done, failed=failed)

    def choose():
        path = filedialog.askopenfilename(
            title="Выберите сертификат", filetypes=[("Сертификаты", "*.crt *.pem *.cer"), ("Все файлы", "*")])
        if path:
            state["path"] = path
            show_info(cert_subject(path))
            cert_status.configure(text="Файл выбран", foreground="#1b6b1b")

    def install():
        path = state["path"]
        if not path:
            path = builtin_certificate()
            state["path"] = path
            show_info(cert_subject(path) + "\n\n(встроенный сертификат)")
            cert_status.configure(text="Используется встроенный сертификат",
                                  foreground="#8a6d00")
        info = cert_subject(path)
        if not messagebox.askyesno(APP_TITLE, "Установить этот сертификат в доверенные?\n\n" + info):
            return

        def work():
            result = privileged(["--cert-system", path])
            if result.returncode != 0:
                raise RuntimeError((result.stdout or result.stderr).strip())
            tools = None
            if not shutil.which("certutil"):
                tools = privileged(["--nss-tools"])
            return install_cert_user(path), tools

        def done(payload):
            messages, tools = payload
            if tools is not None and tools.returncode != 0:
                cert_status.configure(text="Системное хранилище обновлено; "
                                           "certutil установить не удалось",
                                      foreground="#8a6d00")
            show_info(info + "\n\n" + "\n".join(messages))
            cert_status.configure(text="Сертификат установлен", foreground="#1b6b1b")

        run_in_thread("Установка сертификата…", work, done)

    ttk.Button(cert_buttons, text="Скачать с сайта ЕСПД", command=download).pack(side="left")
    ttk.Button(cert_buttons, text="Выбрать файл…", command=choose).pack(side="left", padx=8)
    ttk.Button(cert_buttons, text="Установить сертификат", command=install).pack(side="right")

    # ----- общий статус / установка
    install_frame = ttk.Frame(bottom)

    def do_install():
        result = privileged(["--install"])
        if result.returncode == 0:
            messagebox.showinfo(
                APP_TITLE,
                "Утилита установлена, ярлык добавлен в меню.\n"
                "Если пункта не видно — перезайдите в сеанс или запустите "
                "программу из меню «Программы».")
            install_frame.pack_forget()
        else:
            messagebox.showerror(APP_TITLE, "Не удалось установить:\n" +
                                 (result.stdout or result.stderr).strip())

    def do_install_user():
        result = run([self_path(), "--install-user"])
        if result.returncode == 0:
            messagebox.showinfo(
                APP_TITLE,
                "Ярлык добавлен в меню (для текущего пользователя).\n"
                "Откройте «Настройка АРМ ППЭ» из меню «Программы».")
            install_frame.pack_forget()
        else:
            messagebox.showerror(APP_TITLE, "Не удалось установить ярлык:\n" +
                                 (result.stdout or result.stderr).strip())

    if not is_installed():
        install_frame.pack(fill="x", pady=(0, 6))
        ttk.Label(install_frame,
                  text="Утилита запущена не из системы. Установите ярлык в меню, "
                       "чтобы ей могли пользоваться специалисты.").pack(side="left")
        ttk.Button(install_frame, text="Установить ярлык в меню (один раз)",
                   command=do_install).pack(side="right")
        ttk.Button(install_frame, text="Установить без пароля (для меня)",
                   command=do_install_user).pack(side="right", padx=8)

    footer = ttk.Frame(bottom)
    footer.pack(fill="x")

    author_frame = ttk.Frame(footer)
    author_frame.pack(side="left")
    ttk.Label(author_frame, text="Автор: Ильин И.В.").pack(side="left")
    telegram = tk.Label(author_frame, text="tg.me/ViperSnakeTG", fg="#0b6bcb",
                        cursor="hand2")
    telegram.pack(side="left", padx=8)
    telegram.bind("<Button-1>",
                  lambda event: webbrowser.open("https://t.me/ViperSnakeTG"))

    ttk.Button(footer, text="Ярлык в меню",
               command=do_install_user).pack(side="right", padx=8)
    ttk.Button(footer, text="Закрыть", command=root.destroy).pack(side="right")

    def busy_start(text):
        if not busy_frame.winfo_manager():
            busy_frame.pack(fill="x", before=notebook)
        busy_label.configure(text=text)
        busy_bar.start(10)
        root.update_idletasks()

    def busy_stop():
        busy_bar.stop()
        busy_label.configure(text="")
        busy_frame.pack_forget()

    progress_window = {"window": None}

    def open_progress(text):
        existing = progress_window.get("window")
        if existing is not None and existing.winfo_exists():
            try:
                existing.label.configure(text=text)
            except Exception:  # noqa: BLE001
                pass
            return
        window = tk.Toplevel(root)
        window.title("Выполняется")
        window.transient(root)
        window.resizable(False, False)
        window.geometry("470x150")
        label = ttk.Label(window, text=text, wraplength=430)
        label.pack(padx=16, pady=(18, 8))
        bar = ttk.Progressbar(window, mode="indeterminate", length=410)
        bar.pack(pady=6)
        ttk.Label(window, text="Пожалуйста, подождите — операция выполняется.",
                  foreground="#555555").pack(pady=(0, 14))
        bar.start(10)
        window.label = label
        window.bar = bar
        progress_window["window"] = window

    def close_progress():
        window = progress_window.pop("window", None)
        if window is not None:
            try:
                window.bar.stop()
                window.destroy()
            except Exception:  # noqa: BLE001
                pass

    def run_in_thread(text, work, done, failed=None, dialog=True):
        busy_start(text)
        if dialog:
            open_progress(text)

        def runner():
            try:
                result = work()
            except Exception as error:  # noqa: BLE001
                result = error
            root.after(0, lambda: finish(result))

        def finish(result):
            busy_stop()
            if dialog:
                close_progress()
            if isinstance(result, Exception):
                if failed is not None:
                    failed(result)
                else:
                    messagebox.showerror(APP_TITLE, str(result))
                return
            done(result)

        threading.Thread(target=runner, daemon=True).start()

    def install_from_store(url, filename):
        """Скачать .deb из магазина Astra, поставить его и убрать файл."""
        def work():
            path = fetch_package(url, filename)
            try:
                return privileged(["--apt-install", path])
            finally:
                shutil.rmtree(os.path.dirname(path), ignore_errors=True)
        return work

    def handle_result(result, ok_text, label, notify=True):
        if result.returncode == 0 and result.stdout.startswith("OK"):
            parts = result.stdout.strip().split("\t")
            label.configure(text=ok_text + (": " + parts[1] if len(parts) > 1 else ""),
                            foreground="#1b6b1b")
            if notify:
                messagebox.showinfo(APP_TITLE, ok_text)
        elif result.returncode in (126, 127):
            label.configure(text="Ввод пароля отменён", foreground="#8a6d00")
            if notify:
                messagebox.showwarning(APP_TITLE, "Ввод пароля отменён.")
        else:
            detail = (result.stdout or result.stderr).strip().replace("ERROR\t", "")
            if len(detail) > 1500:
                detail = detail[-1500:]
            label.configure(text=(detail or "Ошибка")[:200], foreground="#b00020")
            message = "Операция завершилась ошибкой:\n\n" + (detail or "Неизвестная ошибка")
            lower_detail = detail.lower()
            if ("unable to locate" in lower_detail
                    or "невозможно найти" in lower_detail
                    or "не удалось найти" in lower_detail):
                message += ("\n\nПакет не найден в репозиториях. "
                            "Откройте «Фикс» → «Исправить репозитории (включить сетевые)» "
                            "и повторите установку.")
            messagebox.showerror(APP_TITLE, message)

    for widget, title in ((tab_start, "Порядок"),
                          (tab_host, "1. Имя ПК"),
                          (tab_net, "2. Сеть"),
                          (tab_wifi, "3. Wi-Fi"),
                          (tab_proxy, "4. Прокси"),
                          (tab_cert, "5. Сертификат"),
                          (tab_kege, "6. КЕГЭ"),
                          (tab_equip, "7. Оборуд."),
                          (tab_fix, "8. Проверка")):
        notebook.add(widget, text=title)
    notebook.select(0)

    for index, arg in enumerate(sys.argv):
        if arg == "--tab" and index + 1 < len(sys.argv):
            try:
                notebook.select(int(sys.argv[index + 1]))
            except Exception:  # noqa: BLE001
                pass

    root.mainloop()


# --------------------------------------------------- запуск графики и ошибки

# Диалоги, которыми можно и спросить, и показать сообщение (UTF-8, GTK/Qt).
ASK_TOOLS = ("zenity", "yad", "kdialog")
# Терминалы — если диалогов нет: текст там читается нормально (в отличие от xmessage,
# который не умеет UTF-8 и показывает кириллицу кракозябрами).
TERMINALS = ("x-terminal-emulator", "xterm", "gnome-terminal",
             "xfce4-terminal", "mate-terminal", "konsole")
# Последний шанс, когда нет ни диалогов, ни терминала.
LAST_RESORT = ("xmessage",)

GUI_PACKAGES = ("python3-tk", "zenity")

DEPS_HINT = """Графический интерфейс запустить не удалось.

Не установлены пакеты:
  • python3-tk — основной интерфейс (модуль tkinter);
  • zenity     — резервный интерфейс и диалог пароля.

Установка в терминале:
    sudo apt update && sudo apt install -y python3-tk zenity

Причина: {reason}"""

# Команда в терминале: показать текст, предложить установку и закрыться по Enter.
TERMINAL_SCRIPT = (
    'cat "$1"; '
    'printf "\\nУстановить python3-tk и zenity сейчас? [y/N] "; '
    'read answer; '
    'case "$answer" in '
    'y|Y|yes|Yes|да|Да|д|Д) '
    'pkexec apt-get install -y python3-tk zenity ;; '
    'esac; '
    'printf "\\nКогда пакеты установятся, запустите утилиту снова.\\n"; '
    'printf "Нажмите Enter, чтобы закрыть окно..."; read _'
)


def tk_problem():
    """Текст ошибки импорта tkinter или None, если модуль доступен."""
    try:
        import tkinter  # noqa: F401
    except Exception as error:  # noqa: BLE001
        return "%s: %s" % (type(error).__name__, error)
    return None


def tk_available():
    return tk_problem() is None


def gui_backend():
    """Какой интерфейс запустится: 'tkinter', 'zenity' или None."""
    if tk_available():
        return "tkinter"
    if shutil.which("zenity"):
        return "zenity"
    return None


def _utf8_env():
    """Окружение с UTF-8 локалью: иначе диалоги показывают кириллицу кракозябрами."""
    env = dict(os.environ)
    for name in ("LC_ALL", "LC_CTYPE", "LANG"):
        value = env.get(name) or ""
        if "utf" in value.lower():
            return env
    env["LC_ALL"] = "C.UTF-8"
    return env


def _write_error_log(text):
    """Сохранить ошибку в файл: при запуске двойным кликом stderr никто не видит."""
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    for directory in (os.path.join(base, "ppe-hostname"), tempfile.gettempdir()):
        try:
            os.makedirs(directory, exist_ok=True)
            path = os.path.join(directory, "startup-error.log")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(time.strftime("%Y-%m-%d %H:%M:%S\n") + text + "\n")
            return path
        except OSError:
            continue
    return None


def _notify_in_terminal(text):
    """Показать текст в терминале (читаемый UTF-8) и предложить установку."""
    try:
        fd, path = tempfile.mkstemp(prefix="ppe-error-", suffix=".txt")
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    except OSError:
        return False
    for terminal in TERMINALS:
        if not shutil.which(terminal):
            continue
        if os.path.basename(terminal).startswith("gnome-terminal"):
            command = [terminal, "--", "sh", "-c", TERMINAL_SCRIPT, "sh", path]
        else:
            command = [terminal, "-e", "sh", "-c", TERMINAL_SCRIPT, "sh", path]
        try:
            process = subprocess.Popen(
                command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, start_new_session=True,
                env=_utf8_env())
        except OSError:
            continue
        # Если терминал сразу завершился с ошибкой (нет -e, нет D-Bus и т.п.),
        # пробуем следующий: иначе пользователь не увидит ничего.
        try:
            process.wait(timeout=1.5)
        except subprocess.TimeoutExpired:
            return True
        if process.returncode == 0:
            return True
    return False


def notify_message(text, title=APP_TITLE, error=True):
    """Показать сообщение без tkinter: zenity/yad/kdialog → терминал → xmessage."""
    text = text.strip()
    for tool in ASK_TOOLS:
        if not shutil.which(tool):
            continue
        if tool == "kdialog":
            command = ["kdialog", "--title", title, "--error", text]
        elif tool == "yad":
            command = ["yad", "--title=" + title,
                       "--image=dialog-error" if error else "--image=dialog-information",
                       "--text=" + text, "--button=OK:0", "--width=560"]
        else:
            command = [tool, "--error" if error else "--info",
                       "--title=" + title, "--text=" + text]
        result = _spawn(command, timeout=900, env=_utf8_env())
        if result is not None and result.returncode == 0:
            return True
    if _notify_in_terminal(text):
        return True
    for tool in LAST_RESORT:
        if shutil.which(tool):
            result = _spawn([tool, "-center", "-title", title, text],
                            timeout=900, env=_utf8_env())
            if result is not None and result.returncode == 0:
                return True
    return False


def ask_confirm(text, title=APP_TITLE, ok_label="Установить", cancel_label="Позже"):
    """Вопрос «да/нет» нормальным диалогом. Без диалогов возвращает False."""
    if shutil.which("zenity"):
        result = _spawn(["zenity", "--question", "--title=" + title,
                         "--text=" + text, "--ok-label=" + ok_label,
                         "--cancel-label=" + cancel_label],
                        timeout=900, env=_utf8_env())
        return result is not None and result.returncode == 0
    if shutil.which("kdialog"):
        result = _spawn(["kdialog", "--title", title, "--yes-label", ok_label,
                         "--no-label", cancel_label, "--yesno", text],
                        timeout=900, env=_utf8_env())
        return result is not None and result.returncode == 0
    if shutil.which("yad"):
        result = _spawn(["yad", "--title=" + title, "--text=" + text,
                         "--image=dialog-question",
                         "--button=" + ok_label + ":0",
                         "--button=" + cancel_label + ":1"],
                        timeout=900, env=_utf8_env())
        return result is not None and result.returncode == 0
    return False


def _refresh_tk():
    """Перепроверить tkinter после установки пакета python3-tk."""
    importlib.invalidate_caches()
    return tk_available()


def startup_failure(reason):
    """Нет ни tkinter, ни zenity: объяснить причину и предложить установку."""
    text = DEPS_HINT.format(reason=reason)
    log_path = _write_error_log(text)
    suffix = ("\n\nПодробности сохранены:\n" + log_path) if log_path else ""

    if _first_available(ASK_TOOLS) is not None and ask_confirm(
            "Не найдены python3-tk и zenity —\n"
            "запускать графический интерфейс нечем.\n\n"
            "Установить пакеты сейчас?\n"
            "(потребуется пароль администратора)"):
        result = privileged(["--apt-online", "|".join(GUI_PACKAGES)])
        if result.returncode == 0 and _refresh_tk():
            gui_main()
            return 0
        detail = (result.stdout or result.stderr or "").strip()
        notify_message("Установить пакеты не удалось.\n\n" + text +
                       ("\n\nОтвет apt:\n" + detail[-700:] if detail else ""))
        print(text, file=sys.stderr)
        return 2

    notify_message(text + suffix)
    print(text, file=sys.stderr)
    return 2


def _report_crash():
    """Показать непредвиденную ошибку, а не молча упасть при запуске двойным кликом."""
    text = "Утилита остановлена из-за ошибки:\n\n" + traceback.format_exc()
    log_path = _write_error_log(text)
    suffix = ("\n\nПодробности сохранены:\n" + log_path) if log_path else ""
    notify_message("Работа прервана из-за ошибки.\n\n" + text[-1200:] + suffix)
    print(text, file=sys.stderr)


def check_deps():
    """Отчёт о зависимостях: ./ppe-hostname --check-deps."""
    runtime = os.environ.get("PPE_RUNTIME")
    lines = ["Файл: " + self_path(),
             "python3: " + sys.version.split()[0],
             "вшитый Tk/Tcl: " + ("да (" + runtime + ")" if runtime
                                  else "нет — используется системный"),
             "tkinter: " + ("есть" if tk_available()
                            else "НЕТ — нужен пакет python3-tk")]
    for tool in ASK_TOOLS + TERMINALS[:1] + LAST_RESORT:
        lines.append("%s: %s" % (tool, "есть" if shutil.which(tool) else "нет"))
    for tool in ("pkexec", "sudo"):
        lines.append("%s: %s" % (tool, "есть" if shutil.which(tool) else "нет"))
    print("\n".join(lines))
    backend = gui_backend()
    if backend is None:
        print("RESULT: интерфейс не запустится, установите python3-tk и zenity")
        return 1
    print("RESULT: интерфейс запустится (%s)" % backend)
    return 0

# --------------------------------------------------------------- zenity GUI

def zenity_main():
    def z(*args):
        return subprocess.run(["zenity", *args], capture_output=True, text=True)

    if not is_installed():
        if z("--question", "--title=" + APP_TITLE,
             "--text=Установить ярлык в меню? (один раз)").returncode == 0:
            privileged(["--install"])

    choice = z("--list", "--title=" + APP_TITLE,
               "--column=Действие",
               "Имя компьютера (hostname)", "Статический IP", "Прокси-сервер",
               "Сертификат ЕСПД").stdout.strip()
    if not choice:
        return 0

    if choice.startswith("Имя"):
        name = z("--entry", "--title=" + APP_TITLE,
                 "--text=Текущее имя: %s\nНовое имя:" % current_hostname()).stdout.strip().lower()
        if not name or not NAME_RE.match(name):
            z("--error", "--text=Недопустимое имя.\n" + HINT)
            return 2
        result = privileged(["--apply", name])
    elif choice.startswith("Статический"):
        device = ethernet_devices()
        if not device:
            z("--error", "--text=Не найден проводной интерфейс.")
            return 1
        values = z("--forms", "--title=" + APP_TITLE,
                   "--add-entry=IP-адрес", "--add-entry=Маска/префикс",
                   "--add-entry=Шлюз", "--add-entry=DNS 1", "--add-entry=DNS 2")
        if values.returncode != 0:
            return 0
        ip, mask, gw, dns1, dns2 = values.stdout.strip().split("|")
        try:
            ip, prefix, gw, dns = validate_network(ip, mask, gw, dns1 + "," + dns2)
        except ValueError as error:
            z("--error", "--text=" + str(error))
            return 2
        refresh_net_info()
        result = privileged(["--net-static", "%s|%s/%d|%s|%s|1500" %
                             (device[0], ip, prefix, gw, ",".join(dns))])
    elif choice.startswith("Прокси"):
        values = z("--forms", "--title=" + APP_TITLE,
                   "--add-entry=Сервер", "--add-entry=Порт").stdout.strip()
        host, port = values.split("|")
        result = privileged(["--env-proxy", "%s|%s|%s" % (host, port, BYPASS_DEFAULT)])
        apply_proxy_user(host, port, BYPASS_DEFAULT)
    else:
        try:
            fd, path = tempfile.mkstemp(prefix="espd-ca-", suffix=".crt")
            os.close(fd)
            download_certificate(CERT_URL, path)
        except Exception as error:  # noqa: BLE001
            z("--error", "--text=Не удалось скачать сертификат: %s" % error)
            return 1
        result = privileged(["--cert-system", path])
        install_cert_user(path)

    if result.returncode == 0:
        z("--info", "--text=Готово.")
        return 0
    z("--error", "--text=Ошибка: " + (result.stdout or result.stderr).strip())
    return 1


TOUCHPAD_XORG = """Section "InputClass"
    Identifier "Graviton N15I touchpad: corrected buttons and taps"
    MatchIsTouchpad "on"
    MatchProduct "ALPS0001:00 0911:5288 Touchpad"
    Driver "synaptics"
    Option "SoftButtonAreas" "0 339 775 0 0 0 0 0"
    Option "TapButton1" "1"
    Option "TapButton2" "2"
    Option "TapButton3" "3"
EndSection
"""

TOUCHPAD_SCRIPT = """#!/bin/sh
# Исправление кнопок и тапов тачпада ALPS/Hantick 0911:5288 (Гравитон Н15И-К2)
sleep 2
ID=$(xinput list --id-only "ALPS0001:00 0911:5288 Touchpad" 2>/dev/null)
[ -z "$ID" ] && exit 0
xinput set-prop "$ID" "Synaptics ClickPad" 1 2>/dev/null
xinput set-prop "$ID" "Synaptics Soft Button Areas" 0 339 775 0 0 0 0 0 2>/dev/null
xinput set-prop "$ID" "Synaptics Tap Action" 1 2 0 0 1 2 3 2>/dev/null
xinput set-button-map "$ID" 1 3 1 2>/dev/null
exit 0
"""

TOUCHPAD_DESKTOP = """[Desktop Entry]
Type=Application
Name=Исправление кнопок тачпада
Exec=%s/.local/bin/ppe-touchpad-fix.sh
Terminal=false
X-GNOME-Autostart-enabled=true
NoDisplay=true
"""

TOUCHPAD_DEVICE = "ALPS0001:00 0911:5288 Touchpad"


def apply_touchpad_user():
    """Применяет настройки тачпада и создаёт автозапуск для пользователя."""
    result = run(["xinput", "list", "--id-only", TOUCHPAD_DEVICE])
    device_id = result.stdout.strip()
    if not device_id:
        return False, "Тачпад Гравитон (ALPS 0911:5288) не найден."
    commands = [
        ["xinput", "set-prop", device_id, "Synaptics ClickPad", "1"],
        ["xinput", "set-prop", device_id, "Synaptics Soft Button Areas",
         "0", "339", "775", "0", "0", "0", "0", "0"],
        ["xinput", "set-prop", device_id, "Synaptics Tap Action",
         "1", "2", "0", "0", "1", "2", "3"],
        ["xinput", "set-button-map", device_id, "1", "3", "1"],
    ]
    errors = []
    for command in commands:
        checked = run(command)
        if checked.returncode != 0:
            errors.append((checked.stderr or "").strip())
    home = os.path.expanduser("~")
    bin_dir = os.path.join(home, ".local", "bin")
    autostart = os.path.join(home, ".config", "autostart")
    os.makedirs(bin_dir, exist_ok=True)
    os.makedirs(autostart, exist_ok=True)
    script_path = os.path.join(bin_dir, "ppe-touchpad-fix.sh")
    with open(script_path, "w", encoding="utf-8") as handle:
        handle.write(TOUCHPAD_SCRIPT)
    os.chmod(script_path, 0o755)
    with open(os.path.join(autostart, "ppe-touchpad-fix.desktop"), "w",
              encoding="utf-8") as handle:
        handle.write(TOUCHPAD_DESKTOP % home)
    if errors:
        return True, "применено частично"
    return True, "применено"


def save_touchpad_xorg():
    path = "/usr/share/X11/xorg.conf.d/98-graviton-leftclick.conf"
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(TOUCHPAD_XORG)
    os.chmod(path, 0o644)
    return path


def _pkg_installed(name):
    result = run(["dpkg-query", "-W", "-f", "${Status}", name])
    return result.stdout.strip() == "install ok installed"


APT_SOURCES = "/etc/apt/sources.list"

APT_SOURCES_CONTENT = """# Репозитории Astra Linux SE 1.8 (сетевые). Создано утилитой настройки АРМ ППЭ
deb https://download.astralinux.ru/astra/stable/1.8_x86-64/repository-main/ 1.8_x86-64 main contrib non-free non-free-firmware
deb https://download.astralinux.ru/astra/stable/1.8_x86-64/repository-extended/ 1.8_x86-64 main contrib non-free non-free-firmware
"""


def polkit_status_text():
    user = os.environ.get("USER") or "пользователь"
    result = run(["pkcheck", "--action-id",
                  "org.freedesktop.NetworkManager.settings.modify.system",
                  "--process", str(os.getpid())])
    if result.returncode == 0:
        state = "разрешено (смена сети без пароля)"
    elif result.returncode == 1:
        state = "запрещено — нажмите «Исправить права polkit (сеть)»"
    elif result.returncode == 2:
        state = "требуется пароль администратора"
    else:
        state = "не удалось проверить (код %d)" % result.returncode
    return "Пользователь: %s\nПрава NetworkManager: %s" % (user, state)


def install_polkit_rule(user):
    rules_dir = "/etc/polkit-1/rules.d"
    os.makedirs(rules_dir, exist_ok=True)
    path = os.path.join(rules_dir, "00-nm-%s.rules" % user)
    content = (
        "// NetworkManager для пользователя %s (создано утилитой настройки АРМ ППЭ)\n"
        "polkit.addRule(function(action, subject) {\n"
        "    if (subject.user == \"%s\" &&\n"
        "        action.id.indexOf(\"org.freedesktop.NetworkManager.\") === 0) {\n"
        "        return polkit.Result.YES;\n"
        "    }\n"
        "});\n" % (user, user)
    )
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(content)
    os.chmod(path, 0o644)
    return path


def token_status_text():
    lines = []
    active = run(["systemctl", "is-active", "pcscd"]).stdout.strip()
    lines.append("Служба pcscd: " + (active or "неизвестно"))
    readers = 0
    cards = 0
    result = run(["opensc-tool", "-l"], timeout=20)
    for line in result.stdout.splitlines():
        stripped = line.strip()
        if stripped and stripped[0].isdigit():
            readers += 1
            if "Yes" in stripped:
                cards += 1
    lines.append("Считывателей: %d, карт в них: %d" % (readers, cards))
    usb = []
    for line in run(["lsusb"], timeout=20).stdout.splitlines():
        lower = line.lower()
        if any(word in lower for word in ("rutoken", "jacarta", "aktiv", "smart")):
            usb.append(line.split(" ID ", 1)[-1])
    lines.append("USB-токены: " + (", ".join(usb) if usb else "не найдены"))
    lib = "/usr/lib/librtpkcs11ecp.so"
    lines.append("Библиотека Рутокен (PKCS#11): " +
                 ("установлена" if os.path.exists(lib)
                  else "не установлена — нажмите «Установить библиотеку Рутокен»"))
    if readers and not cards:
        lines.append("Токен вставлен, но карта не читается — перезапустите pcscd.")
    elif not readers:
        lines.append("Считыватель не обнаружен — проверьте USB-порт и токен.")
    return "\n".join(lines)


def install_rutoken_library():
    tmpdir = tempfile.mkdtemp(prefix="rutoken-")
    path = os.path.join(tmpdir, "librtpkcs11ecp.so")
    download_artifact(RUTOKEN_URL, path, 300, "librtpkcs11ecp.so")
    for target in ("/usr/lib/librtpkcs11ecp.so",
                   "/usr/lib/x86_64-linux-gnu/librtpkcs11ecp.so"):
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copy2(path, target)
        os.chmod(target, 0o644)
    module_dir = "/usr/share/p11-kit/modules"
    os.makedirs(module_dir, exist_ok=True)
    with open(os.path.join(module_dir, "rutoken.module"), "w",
              encoding="utf-8") as handle:
        handle.write("module: /usr/lib/librtpkcs11ecp.so\n")
    run(["systemctl", "restart", "pcscd"])
    return True


def fix_token_service():
    env = dict(os.environ, DEBIAN_FRONTEND="noninteractive")
    run(["apt-get", "install", "-y", "pcscd", "pcsc-tools", "opensc"],
        env=env, timeout=APT_TIMEOUT)
    run(["systemctl", "enable", "pcscd"])
    run(["systemctl", "restart", "pcscd"])
    run(["udevadm", "control", "--reload-rules"])
    run(["udevadm", "trigger"])
    time.sleep(1)
    return True


def timedate_status_text():
    def check(action):
        return run(["pkcheck", "--action-id", action,
                    "--process", str(os.getpid())]).returncode

    codes = []
    for action in ("ru.rusbitech.fly.date.set-time",
                   "ru.astralinux.ase.asetimesynchrosettings.set",
                   "org.freedesktop.timedate1.set-time",
                   "org.kde.kcontrol.kcmclock.save"):
        code = check(action)
        if code != 127:
            codes.append(code)
    if not codes:
        state = "не удалось проверить"
    elif any(code == 0 for code in codes):
        state = "разрешено (изменение времени без пароля)"
    elif any(code == 2 for code in codes):
        state = "требуется пароль администратора"
    else:
        state = "запрещено — нажмите «Исправить права на время»"
    return "Права на изменение времени: %s" % state


def install_timedate_rule(user):
    rules_dir = "/etc/polkit-1/rules.d"
    os.makedirs(rules_dir, exist_ok=True)
    path = os.path.join(rules_dir, "00-timedate-%s.rules" % user)
    content = (
        "// Изменение времени/даты (создано утилитой настройки АРМ ППЭ)\n"
        "polkit.addRule(function(action, subject) {\n"
        "    var id = action.id;\n"
        "    if (id.indexOf(\"timedate\") !== -1 ||\n"
        "        id.indexOf(\"kcmclock\") !== -1 ||\n"
        "        id.indexOf(\"clock\") !== -1 ||\n"
        "        id.indexOf(\"fly.date\") !== -1 ||\n"
        "        id.indexOf(\"asetimesynchro\") !== -1) {\n"
        "        if (subject.user == \"%s\" || subject.isInGroup(\"astra-admin\")) {\n"
        "            return polkit.Result.YES;\n"
        "        }\n"
        "        if (subject.local && subject.active) {\n"
        "            return polkit.Result.YES;\n"
        "        }\n"
        "    }\n"
        "});\n" % user
    )
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(content)
    os.chmod(path, 0o644)
    return path


CHECK_PACKAGES = ["sane", "qpdf", "pdfarranger", "okular", "foxitreader",
                 "libreoffice-core", "nautilus", "caja", "pycharm"]

# Этих пакетов нет в репозиториях Astra — они ставятся из магазина easyastra.ru.
STORE_PACKAGES = ("codeblocks", "devcpp", "pycharm", "r7-office", "foxitreader")

# apt-cache policy пишет разное в зависимости от локали
UNAVAILABLE_CANDIDATES = ("", "(нет)", "(отсутствует)", "(none)", "none")


KEGE_APT_PACKAGES = ["python3", "g++", "gdb", "openjdk-17-jdk", "fpc",
                     "kate", "gedit", "gimp", "inkscape", "kolourpaint",
                     "p7zip-full", "ark", "zip", "unzip",
                     "nautilus", "caja", "mc",
                     "libreoffice", "libreoffice-writer", "libreoffice-calc",
                     "libreoffice-impress", "okular", "pdfarranger", "qpdf"]

KEGE_STORE_PACKAGES = [
    (CODEBLOCKS_URL, "codeblocks.deb", "Code::Blocks"),
    (DEVCPP_URL, "devcpp.deb", "Dev-C++"),
    (FOXIT_URL, "foxitreader.deb", "Foxit Reader"),
    (PYCHARM_URL, "pycharm.deb", "PyCharm"),
    (R7OFFICE_URL, "r7-office.deb", "R7-Office"),
]

# имя пакета dpkg для файла из магазина
STORE_PACKAGE_NAMES = {"codeblocks.deb": "codeblocks",
                       "devcpp.deb": "devcpp",
                       "foxitreader.deb": "foxitreader",
                       "pycharm.deb": "pycharm",
                       "r7-office.deb": "r7-office"}


def apt_candidate(name):
    """Версия-кандидат в репозиториях ('' если пакета нет)."""
    result = run(["apt-cache", "policy", name])
    for line in result.stdout.splitlines():
        stripped = line.strip()
        if stripped.startswith("Кандидат:") or stripped.startswith("Candidate:"):
            value = stripped.split(":", 1)[1].strip()
            return "" if value.lower() in UNAVAILABLE_CANDIDATES else value
    return ""


def version_at_least(current, required):
    """current >= required по правилам сравнения версий dpkg."""
    if not current or not required:
        return False
    result = run(["dpkg", "--compare-versions", current, "ge", required])
    return result.returncode == 0


def store_versions():
    """Версии файлов магазина на зеркале: {имя файла: версия}."""
    versions = {}
    for base in local_mirror_bases():
        url = base + MIRROR_FILES_SUBDIR + "/versions.txt"
        try:
            with urllib.request.urlopen(url, timeout=6) as response:
                data = response.read().decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            continue
        for line in data.splitlines():
            parts = line.split()
            if len(parts) == 2:
                versions[parts[0]] = parts[1]
        break
    return versions


def plan_kege_install():
    """Что реально надо ставить: (apt_todo, apt_skip, store_todo, store_skip).

    Установленное и не устаревшее пропускается, чтобы не качать заново
    сотни мегабайт.
    """
    apt_todo, apt_skip = [], []
    for name in KEGE_APT_PACKAGES:
        current = _pkg_version(name)
        candidate = apt_candidate(name)
        if current and (not candidate or version_at_least(current, candidate)):
            apt_skip.append((name, current))
        else:
            apt_todo.append(name)

    versions = store_versions()
    store_todo, store_skip = [], []
    for url, filename, title in KEGE_STORE_PACKAGES:
        package = STORE_PACKAGE_NAMES.get(filename, "")
        current = _pkg_version(package) if package else ""
        fresh = versions.get(filename, "")
        if current and (not fresh or version_at_least(current, fresh)):
            store_skip.append((title, current))
        else:
            store_todo.append((url, filename, title))
    return apt_todo, apt_skip, store_todo, store_skip


def packages_availability_text():
    """Что видит apt: доступен ли пакет в текущих источниках."""
    lines = []
    local_mirror = os.path.exists(LOCAL_APT_PATH)
    for name in CHECK_PACKAGES:
        if name in STORE_PACKAGES:
            lines.append("%s: ставится из магазина Astra (easyastra.ru)" % name)
            continue
        result = run(["apt-cache", "policy", name])
        candidate = ""
        for line in result.stdout.splitlines():
            stripped = line.strip()
            if stripped.startswith("Кандидат:") or stripped.startswith("Candidate:"):
                candidate = stripped.split(":", 1)[1].strip()
                break
        if candidate.lower() not in UNAVAILABLE_CANDIDATES:
            lines.append("%s: доступен (%s)" % (name, candidate))
        elif local_mirror:
            lines.append("%s: НЕТ в локальном зеркале — проверьте, что "
                         "синхронизированы main и extended" % name)
        else:
            lines.append("%s: НЕТ в репозиториях" % name)
    return "\n".join(lines)


def apt_repos_text():
    if not os.path.exists(APT_SOURCES):
        return "sources.list не найден"
    lines = open(APT_SOURCES, encoding="utf-8", errors="replace").read().splitlines()
    active = [line.strip() for line in lines
              if line.strip() and not line.strip().startswith("#")]
    network = [line for line in active if line.startswith("deb ") and "http" in line]
    cdrom = [line for line in active if line.startswith("deb ") and "cdrom:" in line]
    result = ["Сетевых репозиториев: %d" % len(network)]
    result.append("Диск (cdrom): " + ("подключён" if cdrom else "нет"))
    for line in network[:4]:
        parts = line.split()
        if len(parts) > 1:
            result.append(" • " + parts[1])
    if not network:
        result.append("Сетевых репозиториев нет — нажмите «Исправить репозитории».")
    return "\n".join(result)


def restore_apt_repos():
    backup = APT_SOURCES + ".bak-ppe"
    if os.path.exists(APT_SOURCES) and not os.path.exists(backup):
        try:
            shutil.copy2(APT_SOURCES, backup)
        except OSError:
            pass
    with open(APT_SOURCES, "w", encoding="utf-8") as handle:
        handle.write(APT_SOURCES_CONTENT)
    return True


def dpkg_status_text():
    """Состояние пакетного менеджера."""
    lines = []
    result = run(["dpkg", "--audit"])
    audit = result.stdout.strip()
    if audit:
        lines.append("Обнаружены проблемы:")
        lines.append(audit[:1500])
    else:
        lines.append("dpkg: проблем не найдено")
    broken = 0
    result = run(["dpkg-query", "-W", "-f", "${Status}\n"])
    for line in result.stdout.splitlines():
        if line and "installed" not in line:
            broken += 1
    lines.append("Пакетов не в состоянии installed: %d" % broken)
    return "\n".join(lines)


def _pkg_version(name):
    result = run(["dpkg-query", "-W", "-f", "${Status}\t${Version}", name])
    text = result.stdout.strip()
    if "install ok installed" in text:
        parts = text.split("\t")
        if len(parts) > 1 and parts[1]:
            return parts[1]
    return ""


def _short_version(value):
    if not value:
        return ""
    value = value.split(":", 1)[-1]
    value = value.split("-")[0]
    return value


KEGE_PACKAGES = [
    ("Python 3", "python3"),
    ("G++", "g++"),
    ("GDB", "gdb"),
    ("Java (JDK)", "openjdk-17-jdk"),
    ("Code::Blocks", "codeblocks"),
    ("Dev-C++", "devcpp"),
    ("Free Pascal", "fpc"),
    ("PyCharm", "pycharm"),
    ("LibreOffice", "libreoffice-core"),
    ("R7-Office", "r7-office"),
    ("Okular", "okular"),
    ("Foxit Reader", "foxitreader"),
    ("PDF Arranger", "pdfarranger"),
    ("qpdf", "qpdf"),
    ("Kate", "kate"),
    ("Gedit", "gedit"),
    ("GIMP", "gimp"),
    ("Inkscape", "inkscape"),
    ("KolourPaint", "kolourpaint"),
    ("7-Zip", "p7zip-full"),
    ("Ark", "ark"),
    ("zip", "zip"),
    ("unzip", "unzip"),
    ("Nautilus", "nautilus"),
    ("Caja", "caja"),
    ("Midnight Commander", "mc"),
]


def kege_status_items():
    """Список программ КЕГЭ: (название, версия или None)."""
    items = []
    for name, package in KEGE_PACKAGES:
        version = _short_version(_pkg_version(package))
        items.append((name, version or None))
    return items


def kege_status_text():
    lines = ["Компоненты для КЕГЭ:"]
    for name, version in kege_status_items():
        lines.append("%s: %s" % (name, version or "нет"))
    return "\n".join(lines)


def components_text():
    lines = []
    embedded = has_embedded("PANTUM_SANE_B64") and has_embedded("PANAKVS_B64")
    lines.append("Встроенные драйверы: " +
                 ("есть" if embedded else "нет (загрузка из интернета)"))
    lines.append("Pantum M6550NW: " + ("драйвер установлен"
                                      if _pkg_installed("pantum-m6500-series-sane")
                                      else "драйвер не установлен"))
    panasonic = bool(glob.glob("/usr/lib/x86_64-linux-gnu/sane/libsane-panakvs*"))
    lines.append("Panasonic KV-SL1056: " + ("драйвер установлен" if panasonic
                                            else "драйвер не установлен"))
    xerox = _pkg_installed("sane-airscan") and _pkg_installed("ipp-usb")
    lines.append("Xerox B205: " + ("поддержка есть (sane-airscan/ipp-usb)" if xerox
                                   else "нет sane-airscan/ipp-usb"))
    lines.append("КриптоПро CSP: " + ("установлен" if _pkg_installed("lsb-cprocsp-base")
                                      else "не установлен"))
    gia = _pkg_installed("gia11-ppe")
    service = run(["systemctl", "is-active", "gia11_cpd"]).stdout.strip()
    lines.append("АРМ ГИА-11: " + ("установлен" if gia else "не установлен") +
                 (" (служба: %s)" % service if service else ""))
    return "\n".join(lines)


def scanners_text():
    result = run(["scanimage", "-L"], timeout=60)
    text = result.stdout.strip()
    return text if text else "Сканеры не найдены"


def self_test():
    """Проверка, что графические зависимости на месте (для развёртывания парка)."""
    problem = tk_problem()
    if problem is not None:
        print("SELFTEST_FAIL\t" + problem)
        return 2
    import tkinter as tk
    root = tk.Tk()
    root.title(APP_TITLE)
    root.update_idletasks()
    root.update()
    root.destroy()
    print("SELFTEST_OK")
    return 0


def main():
    argv = sys.argv[1:]
    if argv and argv[0] == "--serve":
        return serve_forever()
    if argv and argv[0] == "--install-user":
        return helper_main(argv)
    if argv and argv[0] in ("--apply", "--install", "--net-static", "--net-dhcp",
                            "--apt-install", "--panasonic-install",
                            "--install-pantum", "--install-panasonic", "--install-xerox",
                            "--touchpad-persist", "--apt-online", "--fix-dpkg", "--fix-repos",
                            "--fix-polkit", "--fix-timepolkit", "--fix-token", "--install-rutoken", "--install-archive", "--install-csp-archive",
                            "--set-local-apt", "--unset-local-apt", "--apt-update",
                            "--mirror-host", "--mirror-host-off",
                            "--wifi-connect",
                            "--env-proxy", "--env-proxy-off", "--cert-system",
                            "--nss-tools"):
        if os.geteuid() != 0:
            print("ERROR\tТребуются права администратора")
            return 3
        return helper_main(argv)
    if argv and argv[0] == "--check-net":
        print(validate_network(*argv[1:5]))
        return 0
    if argv and argv[0] == "--proxy-for":
        print(proxy_host_for_region(argv[1]))
        return 0
    if argv and argv[0] == "--self-test":
        return self_test()
    if argv and argv[0] == "--check-deps":
        return check_deps()
    if argv and argv[0] == "--check-mirror":
        print(mirror_status(probe=True))
        return 0
    if argv and argv[0] == "--zenity":
        return zenity_main()

    problem = tk_problem()
    if problem is None:
        gui_main()
        return 0
    # tkinter нет — пробуем резервный интерфейс, а если и его нет, объясняем
    # причину и предлагаем доустановить пакеты (раньше здесь был голый traceback).
    if shutil.which("zenity"):
        return zenity_main()
    return startup_failure(problem)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001
        _report_crash()
        sys.exit(1)

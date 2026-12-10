# Настройка АРМ ППЭ (Astra Linux SE 1.8)

**Автор:** Ильин И.В. · **Telegram:** [tg.me/ViperSnakeTG](https://t.me/ViperSnakeTG)

Утилита с графическим интерфейсом для подготовки рабочих станций ППЭ:
имя компьютера, статический IP, Wi-Fi, прокси, сертификат ЕСПД,
установка драйверов сканеров/МФУ, КриптоПро CSP и АРМ ГИА-11.

Один исполняемый файл (ELF): драйверы, сертификат и **рантайм Tk/Tcl** встроены
внутрь. Ни интернет, ни пакет `python3-tk`, ни `zenity` на целевой машине не
нужны — утилита запускается на «чистой» Astra Linux сразу с флешки. Все
привилегированные действия выполняются через системный диалог пароля (pkexec,
резерв — sudo с zenity), вводить команды в терминале не нужно.

## Возможности

| Вкладка | Что делает |
|---|---|
| Имя ПК | Уникальный hostname + запись в `/etc/hosts` |
| Оборудование | Драйверы Pantum, Panasonic, Xerox; сканеры и принтеры; токены (Рутокен); КриптоПро из архива `linux-amd64_deb.tgz`; АРМ ГИА (.deb/.tgz); фикс тачпада Гравитон |
| КЕГЭ | Среды программирования, офисные пакеты (LibreOffice, R7-Office), текстовые и графические редакторы, архиваторы, файловые менеджеры, PDF-инструменты, проверка компонентов |
| Фикс | Включение сетевых репозиториев Astra, ремонт dpkg/apt и исправление тачпада Гравитон |
| Сеть (IP) | Статический адрес/шлюз/DNS 95.167.167.95, .96, MTU 1500; DHCP; текущие настройки |
| Wi-Fi | Поиск сетей, пароль, скрытые сети, подключение |
| Прокси | Прокси ЕСПД `10.0.<код региона>.52:3128`: gsettings/KDE/`/etc/environment` + профили Firefox (prefs.js) |
| Сертификат | Корневой сертификат ЕСПД в системное хранилище и NSS (Chromium/Electron/Firefox) |

## Две версии

- **Публичная** (лежит в `dist/ppe-hostname`, ~2,4 МБ) — без встроенных
  драйверов, но со вшитым Tk/Tcl; на вкладке «Оборудование» доступна
  онлайн-загрузка драйверов Pantum/Panasonic/Xerox.
- **Личная/офлайн** (~7 МБ) — со всеми драйверами внутри, интернет не нужен
  вообще. Собирается так же, но с файлами в `drivers/`.

## Что нужно на целевой машине

Ничего доустанавливать не нужно:

- `python3` — есть в Astra Linux SE 1.8 по умолчанию (вшитый рантайм собран
  под Python 3.11, как в Astra 1.8);
- графические библиотеки рабочего стола (`libX11`, `libXft`, `libfontconfig`) —
  есть на любой системе с GUI;
- `pkexec` (`policykit-1`) — для получения прав, тоже есть по умолчанию.

Рантайм Tk/Tcl (модуль `tkinter`, `_tkinter`, `libtk8.6`, `libtcl8.6`,
`libBLT`, скрипты Tcl/Tk) лежит внутри ELF в сжатом виде. При первом запуске
он распаковывается в кэш пользователя (`~/.cache/ppe-hostname/tk-<хеш>`,
около 9 МБ), дальше используется оттуда — повторные запуски не тратят время.

Проверить машину перед выдачей:

```bash
./ppe-hostname --check-deps    # что есть, чего нет, откуда взят Tkinter
./ppe-hostname --self-test     # SELFTEST_OK или SELFTEST_FAIL с причиной
```

Если по какой-то причине вшитый рантайм не подошёл (например, на машине
Python другой версии), утилита не падает: она берёт системный `python3-tk`,
затем резервный `zenity`, а если нет и их — показывает причину (диалогом,
в терминале или в `~/.local/state/ppe-hostname/startup-error.log`) и
предлагает доустановить пакеты одним нажатием.

## Сборка

Требуется: `gcc`, `python3` (для сборки). `./build.sh --dist` дополнительно
обновляет готовый файл в `dist/`.

### Рантайм Tk/Tcl

Бинарники Tk/Tcl в репозиторий не входят (как и драйверы). Соберите их один
раз на машине, где стоят пакеты:

```bash
sudo apt install -y python3-tk libtk8.6 libtcl8.6 tcl8.6 tk8.6 tk8.6-blt2.5
./tools/make-tk-bundle.sh      # создаст tk-bundle/ (~9 МБ, в git не попадает)
```

Дальше `./build.sh` сжимает `tk-bundle/` и вшивает его в ELF. Без этого
каталога собирается обычная версия (~170 КБ), которой нужен системный
`python3-tk` или `zenity`.

Важно: `_tkinter.so` привязан к версии Python. `tk-bundle/` должен быть собран
под ту же версию, что на целевых машинах (Astra Linux SE 1.8 — Python 3.11),
поэтому релизы собираются в контейнере `debian:bookworm`.

Проприетарные драйверы в репозиторий не входят. Положите их в `drivers/`:

```
drivers/pantum-sane.deb       # SANE-бэкенд Pantum M6500/M6550
drivers/pantum-printer.deb    # принтерный драйвер Pantum M6500 Series
drivers/libjpeg8.deb          # libjpeg.so.8 (зависимость Pantum)
drivers/panakvs.rpm           # Panasonic libsane-panakvs (KV-SL1056)
drivers/sane-airscan.deb      # sane-airscan (Xerox B205)
drivers/ipp-usb.deb           # ipp-usb (Xerox B205 по USB)
```

Затем:

```bash
./build.sh
```

На выходе — самодостаточный ELF `ppe-hostname`. Если файлы в `drivers/`
отсутствуют, собирается публичная версия с онлайн-загрузкой драйверов.


## Где взять драйверы

В самой утилите на вкладке «Оборудование» есть кнопки **«Pantum (скачать)»**,
**«Panasonic (скачать)»** и **«Xerox (репозиторий)»** — они скачивают и
устанавливают драйверы автоматически (нужен интернет).

Ссылки для ручной сборки:

| Компонент | Источник |
|---|---|
| Pantum M6500/M6550 (архив с `.deb`) | https://www.prink.it/images/FILES/IT/driver/Pantum-M6200-M6500-M6550-M6600-MS6000-Series-LINUX-Driver-V1-4-0-tar.gz |
| Panasonic `libsane-panakvs` (RPM) | http://bugs.rosalinux.ru/rosa/repo-archive/rosa13/rosa13/x86_64/non-free/libsane-panakvs-1.7.0-2-rosa13.x86_64.rpm |
| `libjpeg.so.8` (зависимость Pantum) | http://archive.ubuntu.com/ubuntu/pool/main/libj/libjpeg-turbo/libjpeg-turbo8_2.1.2-0ubuntu1_amd64.deb |
| Xerox B205 (`sane-airscan`, `ipp-usb`) | `sudo apt install sane-airscan ipp-usb` (репозиторий Astra) |

Официальные сайты производителей могут требовать регистрации, поэтому
в утилите используются доступные зеркала и репозитории.

## Программы для КЕГЭ из магазина Astra

Пакетов `codeblocks`, `pycharm`, `r7-office`, `devcpp` и `foxitreader` нет
в репозиториях Astra Linux 1.8 (ни в main, ни в extended). Утилита скачивает
их из магазина `easyastra.ru/store1.8/` и ставит через apt — зависимости
подтягиваются из репозиториев. Для этих кнопок нужен интернет.

| Кнопка | Пакет | Размер |
|---|---|---|
| Code::Blocks | `codeblocks.deb` | ~9 МБ |
| Dev-C++ | `devcpp.deb` | ~7 МБ |
| PyCharm | `pycharm.deb` | ~442 МБ |
| R7-Office | `r7-office.deb` | ~458 МБ |
| Foxit Reader | `foxitreader.deb` | ~10 МБ |

Остальное (Python 3, G++, GDB, JDK 17, Kate, Gedit, GIMP, Inkscape,
KolourPaint, 7-Zip, Ark, Nautilus, Caja, MC, LibreOffice, Okular,
PDF Arranger, qpdf) ставится обычным `apt-get install` из репозиториев Astra.

## Локальный сервер (зеркало)

Для ППЭ без интернета утилита умеет брать всё из локальной сети.

### Что на сервере

Скрипт лежит **в репозитории**, в установленной утилите и в `.deb` его нет.
Нужен сервер (Astra/Debian, root, есть интернет) и ~60 ГБ диска.

```bash
# если репозитория нет — достаточно одного файла
curl -O https://raw.githubusercontent.com/vsnake34/GIA11/main/tools/make-mirror.sh
chmod +x make-mirror.sh
sudo ./make-mirror.sh

# если репозиторий склонирован
cd ~/GIA11 && git pull && chmod +x tools/make-mirror.sh && sudo ./tools/make-mirror.sh
```

Если `sudo` пишет `command not found` — либо вы не в каталоге репозитория, либо
у файла нет бита выполнения: `chmod +x`, либо запустите `sudo sh make-mirror.sh`.

Скрипт ставит nginx и apt-mirror, качает **полное зеркало репозиториев
Astra 1.8** (main + extended), складывает файлы магазина и драйверы в
`/srv/ppe/files` под теми именами, которые запрашивает утилита, пишет манифест
`/srv/ppe/files/manifest.txt` и поднимает сайт. Подпись репозитория отключена
(`[trusted=yes]`) — это рассчитано на закрытую сеть ППЭ.

Объём: репозитории Astra — десятки ГБ, файлы магазина/драйверов — ~1 ГБ.

Чтобы утилита нашла сервер сама, достаточно, чтобы имя **`ppe-mirror`**
резолвилось в адрес сервера (DNS или `/etc/hosts` на АРМ). Настраивать клиенты
не нужно.

### Как это работает на АРМ

- файлы (Code::Blocks, PyCharm, R7-Office, Dev-C++, Foxit, драйверы, Рутокен)
  качаются с `http://ppe-mirror/ppe/files/…`, а если сервер не отвечает —
  из интернета;
- `./ppe-hostname --check-mirror` — что найдено, отвечает ли сервер, какие
  строки apt будут прописаны и **оба ли репозитория (main и extended) отдают
  `Release`**. Если extended не синхронизирован, часть пакетов (qpdf,
  pdfarranger, caja, nautilus) будет помечена как «НЕТ в локальном зеркале»;
- «Фикс» → «Локальный сервер» → **«apt → локальное зеркало»** переключает apt
  на локальный репозиторий, **«apt → интернет»** возвращает обратно.

### Конфиг (не обязателен)

`/etc/ppe-hostname.conf`:

```ini
[downloads]
sources = local,internet        ; сначала локальный сервер, потом интернет
local_base = http://10.0.5.10/ppe
; sources = local              ; только локально (полный офлайн)
; sources = internet           ; только интернет
; local_timeout = 6
; mirror_hosts = ppe-mirror,ppe-mirror.local

[apt]
repo = deb [trusted=yes] http://10.0.5.10/ppe/astra/stable/1.8_x86-64/repository-main 1.8_x86-64 main contrib non-free non-free-firmware
       deb [trusted=yes] http://10.0.5.10/ppe/astra/stable/1.8_x86-64/repository-extended 1.8_x86-64 main contrib non-free non-free-firmware
```

Переменные окружения для отладки: `PPE_MIRROR`, `PPE_INTERNET`, `PPE_SOURCES`.

### Сервер на Windows + WSL

Если nginx стоит в WSL, из локальной сети его не видно — нужен проброс порта на
Windows. Типичная ошибка — «петля»:

```powershell
# ТАК НЕЛЬЗЯ: 0.0.0.0:80 → 127.0.0.1:80 — это тот же самый порт, проброс сам в себя
netsh interface portproxy add v4tov4 listenaddress=0.0.0.0 listenport=80 connectaddress=127.0.0.1 connectport=80
```

Правильно — на IP WSL-машины (он меняется после перезапуска WSL):

```powershell
# одной строкой: hostname -I отдаёт IP с пробелом, поэтому Trim()
$wslIp = (wsl -d Debian hostname -I | Out-String).Trim().Split()[0]
netsh interface portproxy delete v4tov4 listenaddress=0.0.0.0 listenport=80 2>$null
netsh interface portproxy add v4tov4 listenaddress=0.0.0.0 listenport=80 connectaddress=$wslIp connectport=80
New-NetFirewallRule -DisplayName "ppe-mirror 80" -Direction Inbound -Protocol TCP -LocalPort 80 -Action Allow
curl.exe -I http://localhost/ppe/files/manifest.txt      # проверка на сервере
```

Стабильнее — «зеркальная» сеть WSL (Windows 11 22H2+): в `%UserProfile%\.wslconfig`
`[wsl2]` + `networkingMode=mirrored`, затем `wsl --shutdown`. Тогда проброс не нужен.

Ещё вариант без NAT вообще — отдавать дерево с Windows: `caddy file-server --listen :80 --root C:\ppe`.

### Обновление зеркала

- файлы: повторно запустить `tools/make-mirror.sh` — уже скачанное
  пропускается, манифест пересчитывается;
- репозитории: `apt-mirror /etc/apt/mirror.list` по cron (например, ночью).

## Установка (рекомендуется)

1. Скачайте из **Releases** файл `ppe-hostname_<версия>_amd64.deb`.
2. Откройте его двойным кликом — запустится штатный установщик пакетов,
   один раз спросит пароль администратора и поставит утилиту.
3. Дальше работайте из меню: «АРМ ППЭ — настройка рабочего места».

Никаких команд в терминале, `chmod`, `python3-tk` и интернета не требуется.

### Почему нельзя «просто» запустить скачанный ELF

Linux не исполняет файл без бита выполнения, а браузеры и мессенджеры при
скачивании его сбрасывают (GitHub Releases тоже отдаёт файл с правами `644`).
Поэтому двойной клик по скачанному `ppe-hostname` ничего не делает — это
ограничение операционной системы, а не утилиты. Если установка пакетом
не подходит:

- **`ppe-hostname-linux-x86_64.tar.gz`** — распакуйте и запустите
  `ppe-hostname`; архив сохраняет права, ничего дополнительно делать не нужно;
- **`ppe-hostname` (голый ELF)** — `chmod +x ppe-hostname` и запуск;
- на NTFS-флешке (`noexec`) файл не запустится даже с `+x` — скопируйте на диск.

Проверить, что файл рабочий, можно так: `./ppe-hostname --self-test`
(печатает `SELFTEST_OK`).

## Если утилита не запускается

| Симптом | Причина | Что делать |
|---|---|---|
| Двойной клик по скачанному файлу ничего не делает | у файла нет бита выполнения (браузер/мессенджер его сбрасывают) | ставить из `.deb`, либо распаковать `.tar.gz`, либо `chmod +x ppe-hostname` |
| Ничего не происходит с файлом на флешке | флешка смонтирована `noexec` | скопировать на диск |
| Появляется окно с текстом про `python3-tk` и `zenity` | вшитый рантайм не подошёл (другая версия Python) и системного `python3-tk` тоже нет | обновите файл до свежего релиза либо `sudo apt install -y python3-tk zenity` |
| `SELFTEST_FAIL … No module named 'tkinter'` | сборка без `tk-bundle/` на машине без `python3-tk` | пересоберите со вшитым рантаймом или поставьте `python3-tk` |
| `Не запускается: не удалось запустить python3` | в системе нет `python3` | `sudo apt install -y python3` |
| Интерфейс упрощённый, без вкладок | сработал резервный режим `zenity` | `./ppe-hostname --check-deps` покажет, взят ли вшитый Tkinter |
| Вшитый Tkinter не используется | кэш `~/.cache` или `/tmp` смонтирован с `noexec`, либо несовпадение версии Python | `--check-deps` покажет причину; можно поставить `python3-tk` |
| «Операция завершилась ошибкой: … timed out» при установке пакета | apt не успел скачать пакет с зависимостями (в старых версиях лимит был 120 с) | повторите установку: в v1.43 лимит 30 минут; если apt ругается на блокировку — «Фикс» → «Починить dpkg/apt» |

При любой ошибке запуска причина пишется в
`~/.local/state/ppe-hostname/startup-error.log` (если домашний каталог
недоступен — в `/tmp/startup-error.log`).

## Релизы

Файл `dist/ppe-hostname` — публичная сборка «с флешки». После правок в `src/`
обновите её, иначе люди продолжат скачивать старый бинарник:

```bash
./build.sh --dist
```

При пуше тега вида `v1.0` GitHub Actions собирает публичную версию
(без встроенных драйверов, но со вшитым Tk/Tcl) в контейнере
`debian:bookworm` — чтобы версия Python и glibc совпадали с Astra Linux 1.8, —
и прикрепляет к релизу три файла: `.deb`, `ppe-hostname-linux-x86_64.tar.gz`
и голый `ppe-hostname`. Перед выкладкой выполняется smoke-тест: `--check-net`,
`--check-deps`, `--self-test` под виртуальным X, запуск без `PATH` и
установка `.deb` с запуском из `/usr/local/bin`.

```bash
git tag v1.0
git push origin v1.0
```

Готовые файлы появятся на странице **Releases** этого репозитория.

## Правовые замечания

- Код утилиты распространяется по лицензии MIT (см. `LICENSE`).
- Драйверы Pantum, Panasonic, Xerox, КриптоПро CSP и АРМ ГИА-11 являются
  собственностью соответствующих правообладателей и в репозиторий не входят.
- Рантайм Tcl/Tk (библиотеки `libtk8.6`, `libtcl8.6`, `libBLT`, скрипты Tcl/Tk,
  модуль `tkinter` из CPython) распространяется по лицензии Tcl/Tk (BSD-подобная)
  и лицензии Python; в репозиторий не коммитится, а собирается скриптом
  `tools/make-tk-bundle.sh` и вшивается в готовый бинарник.
- Корневой сертификат ЕСПД (`ca-root.crt`) — публичный корневой сертификат,
  встроен для установки без доступа к сети.

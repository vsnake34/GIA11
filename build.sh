#!/bin/sh
# Сборка исполняемого файла ppe-hostname.
#
# Драйверы (проприетарные) в репозиторий не входят. Перед сборкой положите их
# в каталог drivers/ под указанными именами:
#   drivers/pantum-sane.deb       — SANE-бэкенд Pantum M6500/M6550
#   drivers/pantum-printer.deb    — принтерный драйвер Pantum M6500 Series
#   drivers/libjpeg8.deb          — libjpeg.so.8 (зависимость Pantum)
#   drivers/panakvs.rpm           — Panasonic libsane-panakvs (KV-SL1056)
#   drivers/sane-airscan.deb      — sane-airscan (Xerox B205, eSCL)
#   drivers/ipp-usb.deb           — ipp-usb (Xerox B205 по USB)
#
# Рантайм Tk/Tcl — в каталоге tk-bundle/ (см. tools/make-tk-bundle.sh).
# Если он есть, Tkinter/Tcl/Tk вшиваются в ELF: утилита запускается на чистой
# Astra Linux без python3-tk, без zenity и без интернета. Если каталога нет,
# собирается обычная версия (ей нужен системный python3-tk или zenity).
#
# Если файла нет, соответствующий компонент просто не будет встроен.
#
# Использование:
#   ./build.sh          — собрать ppe-hostname в корне репозитория;
#   ./build.sh --dist   — дополнительно обновить dist/ppe-hostname.
set -eu
cd "$(dirname "$0")"

update_dist=0
for arg in "$@"; do
    case "$arg" in
        --dist) update_dist=1 ;;
        -h|--help) echo "использование: $0 [--dist]"; exit 0 ;;
        *) echo "build.sh: неизвестный аргумент: $arg" >&2; exit 2 ;;
    esac
done

for tool in python3 gcc; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        echo "build.sh: не найден $tool — установите: sudo apt install -y $tool" >&2
        exit 1
    fi
done

mkdir -p build

python3 - <<'PY'
import base64
import os
import tarfile
import textwrap

mapping = {
    "PANTUM_SANE_B64": "drivers/pantum-sane.deb",
    "PANTUM_PRN_B64": "drivers/pantum-printer.deb",
    "LIBJPEG_B64": "drivers/libjpeg8.deb",
    "PANAKVS_B64": "drivers/panakvs.rpm",
    "SANE_AIRSCAN_B64": "drivers/sane-airscan.deb",
    "IPP_USB_B64": "drivers/ipp-usb.deb",
}

lines = ["# Сгенерировано build.sh — не коммитить", ""]
embedded = 0
for name, path in mapping.items():
    if os.path.exists(path):
        data = open(path, "rb").read()
        encoded = base64.b64encode(data).decode()
        lines.append('%s = """%s"""' % (name, "\n".join(textwrap.wrap(encoded, 76))))
        embedded += 1
    else:
        lines.append('%s = ""' % name)
    lines.append("")
open("src/driver_blobs.py", "w", encoding="utf-8").write("\n".join(lines))

main = open("src/ppe_hostname.py", encoding="utf-8").read()
open("build/combined.py", "w", encoding="utf-8").write("\n".join(lines) + "\n" + main)

script = open("build/combined.py", "rb").read()
# Не собирать ELF с синтаксической ошибкой внутри: у пользователя он упадёт молча.
compile(script, "combined.py", "exec")

bootstrap = open("src/bootstrap.py", "rb").read()
compile(bootstrap, "bootstrap.py", "exec")

payload = b""
if os.path.isdir("tk-bundle") and os.listdir("tk-bundle"):
    def skip_bytecode(info):
        # __pycache__ в архиве не нужен: .pyc всё равно перепроверяются по mtime
        if "__pycache__" in info.name or info.name.endswith(".pyc"):
            return None
        return info

    with tarfile.open("build/payload.tar.xz", "w:xz", preset=6) as archive:
        for name in sorted(os.listdir("tk-bundle")):
            archive.add(os.path.join("tk-bundle", name), arcname=name,
                        filter=skip_bytecode)
    payload = open("build/payload.tar.xz", "rb").read()
else:
    if os.path.exists("build/payload.tar.xz"):
        os.unlink("build/payload.tar.xz")


def emit(name, blob):
    chunks = ["    " + ", ".join(str(byte) for byte in blob[start:start + 16]) + ","
              for start in range(0, len(blob), 16)]
    body = "\n".join(chunks) if chunks else "    0,"
    return ("const unsigned char %s[] = {\n%s\n};\n"
            "const unsigned int %s_len = %d;\n" % (name, body, name, len(blob)))


with open("build/embedded.c", "w", encoding="ascii") as handle:
    handle.write(emit("script_py", script))
    handle.write(emit("bootstrap_py", bootstrap))
    handle.write(emit("payload_bin", payload))

print("Python source: %d bytes" % len(script))
print("embedded drivers: %d of %d" % (embedded, len(mapping)))
if payload:
    print("вшитый Tk/Tcl: %d bytes (утилита не требует python3-tk и интернета)"
          % len(payload))
else:
    print("вшитый Tk/Tcl: нет (нет tk-bundle/) — нужен системный python3-tk или zenity")
PY

gcc -O2 -Wall -o ppe-hostname src/launcher.c build/embedded.c
chmod 0755 ppe-hostname
echo "built: $(stat -c '%s bytes' ppe-hostname)"

if [ "$update_dist" = 1 ]; then
    mkdir -p dist
    cp -f ppe-hostname dist/ppe-hostname
    echo "dist/ppe-hostname: $(stat -c '%s bytes' dist/ppe-hostname)"
fi

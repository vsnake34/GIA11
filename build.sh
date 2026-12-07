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
# Если файла нет, соответствующий компонент просто не будет встроен.
set -e
cd "$(dirname "$0")"

mkdir -p build

python3 - <<'PY'
import base64
import os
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

data = open("build/combined.py", "rb").read()
chunks = []
for start in range(0, len(data), 16):
    chunks.append("    " + ", ".join(str(byte) for byte in data[start:start + 16]) + ",")
open("build/embedded.c", "w", encoding="ascii").write(
    "const unsigned char script_py[] = {\n" + "\n".join(chunks) +
    "\n};\nconst unsigned int script_py_len = %d;\n" % len(data))
print("Python source: %d bytes" % len(data))
print("embedded drivers: %d of %d" % (embedded, len(mapping)))
PY

gcc -O2 -Wall -o ppe-hostname src/launcher.c build/embedded.c
chmod 0755 ppe-hostname
echo "built: $(stat -c '%s bytes' ppe-hostname)"

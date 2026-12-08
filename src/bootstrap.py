#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Запуск ppe-hostname с вшитыми Tk/Tcl.

ELF-лаунчер передаёт сюда два временных файла:
  PPE_PAYLOAD — архив tar.xz с Tkinter, Tcl/Tk и их библиотеками;
  PPE_TEMP    — основной скрипт ppe_hostname.py.

Архив распаковывается в кэш пользователя один раз (путь зависит от хеша
архива), после чего скрипт запускается с подставленными PYTHONPATH,
LD_LIBRARY_PATH, TCL_LIBRARY и TK_LIBRARY. Благодаря этому утилита работает
на «чистой» Astra Linux без пакета python3-tk, без zenity и без интернета
при первом запуске.

Если распаковать архив или подключить Tk не удалось (несовпадение версии
Python, noexec на кэше и т.п.), скрипт запускается как обычно — дальше
сработают системный tkinter, резервный zenity или понятное сообщение об
ошибке из ppe_hostname.py. Ошибка этого файла никогда не должна мешать
запуску утилиты, поэтому всё обёрнуто в try/except.
"""

import glob
import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile

RUNTIME_PREFIX = "tk-"
MARKER = ".ok"
APP_DIR = "ppe-hostname"


def cache_roots():
    """Каталоги-кандидаты для распакованного рантайма, в порядке приоритета."""
    roots = []
    xdg = os.environ.get("XDG_CACHE_HOME")
    if xdg:
        roots.append(xdg)
    home = os.path.expanduser("~")
    if home and home != "~":
        roots.append(os.path.join(home, ".cache"))
    # Последний вариант: /tmp. Если он смонтирован с noexec, проверка
    # _usable() это увидит и рантайм не будет использован.
    roots.append(os.path.join(tempfile.gettempdir(), "ppe-%d" % os.getuid()))
    return roots


def unpack(archive, destination):
    with tarfile.open(archive, "r:xz") as handle:
        try:
            handle.extractall(destination, filter="data")
        except TypeError:  # Python < 3.12: параметра filter нет
            handle.extractall(destination)


def prune(base, keep):
    """Удалить рантаймы от предыдущих версий архива."""
    try:
        for name in os.listdir(base):
            path = os.path.join(base, name)
            if name.startswith(RUNTIME_PREFIX) and os.path.abspath(path) != keep:
                shutil.rmtree(path, ignore_errors=True)
    except OSError:
        pass


def ensure_runtime(archive, digest):
    """Распаковать архив в кэш (или взять уже распакованный). None при неудаче."""
    for root in cache_roots():
        base = os.path.join(root, APP_DIR)
        target = os.path.join(base, RUNTIME_PREFIX + digest)
        if os.path.exists(os.path.join(target, MARKER)):
            return target
        try:
            os.makedirs(base, exist_ok=True)
            temp_dir = tempfile.mkdtemp(prefix=".unpack-", dir=base)
        except OSError:
            continue
        try:
            if os.path.exists(target) and not os.path.exists(os.path.join(target, MARKER)):
                shutil.rmtree(target, ignore_errors=True)
            unpack(archive, temp_dir)
            with open(os.path.join(temp_dir, MARKER), "w", encoding="utf-8") as handle:
                handle.write(digest + "\n")
            try:
                os.rename(temp_dir, target)
            except OSError:
                # Параллельный запуск уже распаковал тот же архив — используем его.
                if not os.path.exists(os.path.join(target, MARKER)):
                    raise
                shutil.rmtree(temp_dir, ignore_errors=True)
        except (OSError, tarfile.TarError, EOFError):
            shutil.rmtree(temp_dir, ignore_errors=True)
            continue
        prune(base, target)
        return target
    return None


def bundle_env(runtime):
    env = dict(os.environ)
    python_dirs = (os.path.join(runtime, "py"),
                   os.path.join(runtime, "lib-dynload"))
    old = env.get("PYTHONPATH")
    env["PYTHONPATH"] = os.pathsep.join(
        list(python_dirs) + ([old] if old else []))
    old = env.get("LD_LIBRARY_PATH")
    env["LD_LIBRARY_PATH"] = os.pathsep.join(
        [os.path.join(runtime, "lib")] + ([old] if old else []))
    env["TCL_LIBRARY"] = os.path.join(runtime, "share", "tcl8.6")
    env["TK_LIBRARY"] = os.path.join(runtime, "share", "tk8.6")
    env["PPE_RUNTIME"] = runtime  # видно в --check-deps
    return env


def abi_matches(runtime):
    """Есть ли в архиве _tkinter под текущую версию Python."""
    major, minor = sys.version_info[:2]
    pattern = "_tkinter.cpython-%d%d-*.so" % (major, minor)
    return bool(glob.glob(os.path.join(runtime, "lib-dynload", pattern)))


def usable(runtime):
    """Проверить, что вшитый Tkinter действительно импортируется."""
    if not abi_matches(runtime):
        return False
    env = bundle_env(runtime)
    env.pop("DISPLAY", None)  # проверка не должна зависеть от графической сессии
    try:
        result = subprocess.run([sys.executable, "-c", "import tkinter"],
                                env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def drop_temp(env):
    """Убрать временные файлы лаунчера и их переменные окружения."""
    for name in ("PPE_PAYLOAD", "PPE_BOOTSTRAP"):
        path = env.pop(name, None) or os.environ.get(name)
        if path:
            try:
                os.unlink(path)
            except OSError:
                pass


def exec_app(script, args, env):
    """Перезапустить интерпретатор на основном скрипте.

    sys.executable бывает пустым, если процесс запущен без PATH: тогда argv[0]
    для execve получился бы пустой строкой. os.execvpe ищет "python3" в PATH
    и переживает пустой sys.executable.
    """
    executable = sys.executable or "python3"
    os.execvpe(executable, [executable, script] + list(args), env)


def main():
    script = os.environ.get("PPE_TEMP")
    archive = os.environ.get("PPE_PAYLOAD")
    if not script or not os.path.exists(script):
        print("ppe-hostname: не найден временный скрипт", file=sys.stderr)
        return 1

    env = None
    if archive and os.path.exists(archive):
        digest = None
        try:
            with open(archive, "rb") as handle:
                digest = hashlib.sha256(handle.read()).hexdigest()[:12]
        except OSError:
            digest = None
        if digest:
            runtime = ensure_runtime(archive, digest)
            if runtime and usable(runtime):
                env = bundle_env(runtime)

    drop_temp(os.environ if env is None else env)
    if env is None:
        env = dict(os.environ)
    exec_app(script, sys.argv[1:], env)
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001 - вшитый рантайм не должен ломать запуск
        script = os.environ.get("PPE_TEMP")
        if script and os.path.exists(script):
            exec_app(script, sys.argv[1:], dict(os.environ))
        raise

/* Запускает встроенный Python-скрипт (ppe_hostname.py) как обычный ELF-файл.
 * Скрипт извлекается во временный файл, т.к. передавать мегабайты через
 * аргументы командной строки нельзя (ограничение MAX_ARG_STRLEN).
 *
 * Если в бинарник вшит рантайм Tk/Tcl (payload_bin), сначала запускается
 * bootstrap_py: он распаковывает архив в кэш пользователя, подставляет пути
 * к Tkinter/Tcl/Tk и только потом запускает скрипт. В этом случае утилите
 * не нужны ни пакет python3-tk, ни zenity, ни интернет при первом запуске.
 */
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

extern const unsigned char script_py[];
extern const unsigned int script_py_len;
extern const unsigned char bootstrap_py[];
extern const unsigned int bootstrap_py_len;
extern const unsigned char payload_bin[];
extern const unsigned int payload_bin_len;

/* Показать сообщение, не полагаясь на Python: его как раз может не быть.
 * xmessage умеет читать текст из файла, поэтому идёт первым. */
static void show_dialog(const char *text)
{
    char path[] = "/tmp/ppe-error-XXXXXX";
    int fd = mkstemp(path);
    if (fd < 0)
        return;
    if (write(fd, text, strlen(text)) < 0) {
        close(fd);
        unlink(path);
        return;
    }
    close(fd);

    char cmd[PATH_MAX + 96];
    snprintf(cmd, sizeof(cmd),
             "xmessage -center -title 'АРМ ППЭ' -file '%s' >/dev/null 2>&1", path);
    if (system(cmd) == 0) {
        unlink(path);
        return;
    }
    snprintf(cmd, sizeof(cmd),
             "zenity --error --title='АРМ ППЭ' --text='Не найден python3. "
             "Установите его: sudo apt install -y python3' >/dev/null 2>&1");
    if (system(cmd) == 0) {
        unlink(path);
        return;
    }
    snprintf(cmd, sizeof(cmd),
             "x-terminal-emulator -e sh -c 'cat \"$1\"; read _' sh '%s' "
             ">/dev/null 2>&1", path);
    if (system(cmd) != 0)
        unlink(path);
}

/* Записать данные во временный файл по шаблону mkstemp (шаблон меняется). */
static int write_blob(char *path, const unsigned char *data, unsigned int len)
{
    int fd = mkstemp(path);
    if (fd < 0)
        return -1;
    unsigned int written = 0;
    while (written < len) {
        ssize_t chunk = write(fd, data + written, len - written);
        if (chunk <= 0) {
            close(fd);
            unlink(path);
            return -1;
        }
        written += (unsigned int)chunk;
    }
    close(fd);
    chmod(path, 0500);
    return 0;
}

int main(int argc, char **argv)
{
    char exe[PATH_MAX];
    ssize_t n = readlink("/proc/self/exe", exe, sizeof(exe) - 1);
    if (n <= 0) {
        perror("readlink");
        return 1;
    }
    exe[n] = '\0';
    setenv("PPE_SELF", exe, 1);

    /* Файловые менеджеры и самодельные ярлыки иногда запускают программу
     * с пустым PATH. Тогда execvp не найдёт python3, а интерпретатор,
     * запущенный без PATH, не сможет определить sys.executable и упадёт.
     * Подставляем системный путь, не затирая существующий. */
    const char *path_env = getenv("PATH");
    if (path_env == NULL || path_env[0] == '\0')
        setenv("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", 1);

    char script_path[] = "/tmp/ppe-src-XXXXXX";
    if (write_blob(script_path, script_py, script_py_len) != 0) {
        perror("mkstemp");
        return 1;
    }
    setenv("PPE_TEMP", script_path, 1);

    /* С вшитым рантаймом запускаем bootstrap, иначе — скрипт напрямую. */
    char payload_path[] = "/tmp/ppe-tk-XXXXXX";
    char bootstrap_path[] = "/tmp/ppe-boot-XXXXXX";
    const char *target = script_path;
    int bundled = 0;

    if (payload_bin_len > 0 && bootstrap_py_len > 0) {
        if (write_blob(payload_path, payload_bin, payload_bin_len) == 0 &&
            write_blob(bootstrap_path, bootstrap_py, bootstrap_py_len) == 0) {
            setenv("PPE_PAYLOAD", payload_path, 1);
            setenv("PPE_BOOTSTRAP", bootstrap_path, 1);
            target = bootstrap_path;
            bundled = 1;
        } else {
            /* Не смогли подготовить рантайм — работаем как без него. */
            unlink(payload_path);
            unlink(bootstrap_path);
        }
    }

    char **args = calloc((size_t)argc + 2, sizeof(char *));
    if (!args) {
        unlink(script_path);
        if (bundled) {
            unlink(payload_path);
            unlink(bootstrap_path);
        }
        return 1;
    }
    int i = 0;
    args[i++] = (char *)"python3";
    args[i++] = (char *)target;
    for (int j = 1; j < argc; j++)
        args[i++] = argv[j];
    args[i] = NULL;

    execvp("python3", args);
    /* Сюда попадаем, только если python3 не найден или не запускается:
     * без него встроенный скрипт не выполнить, поэтому объясняем это сами. */
    int err = errno;
    unlink(script_path);
    if (bundled) {
        unlink(payload_path);
        unlink(bootstrap_path);
    }
    char message[512];
    snprintf(message, sizeof(message),
             "Не запускается: не удалось запустить python3 (%s).\n\n"
             "Установите его в терминале:\n"
             "    sudo apt update && sudo apt install -y python3\n",
             strerror(err));
    fputs(message, stderr);
    show_dialog(message);
    return 127;
}

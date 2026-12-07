/* Запускает встроенный Python-скрипт (ppe_hostname.py) как обычный ELF-файл.
 * Скрипт извлекается во временный файл, т.к. передавать мегабайты через
 * аргументы командной строки нельзя (ограничение MAX_ARG_STRLEN).
 */
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

extern const unsigned char script_py[];
extern const unsigned int script_py_len;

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

    char path[] = "/tmp/ppe-src-XXXXXX";
    int fd = mkstemp(path);
    if (fd < 0) {
        perror("mkstemp");
        return 1;
    }

    unsigned int written = 0;
    while (written < script_py_len) {
        ssize_t chunk = write(fd, script_py + written, script_py_len - written);
        if (chunk <= 0) {
            perror("write");
            close(fd);
            unlink(path);
            return 1;
        }
        written += (unsigned int)chunk;
    }
    close(fd);
    chmod(path, 0500);
    setenv("PPE_TEMP", path, 1);

    char **args = calloc((size_t)argc + 2, sizeof(char *));
    if (!args) {
        unlink(path);
        return 1;
    }
    int i = 0;
    args[i++] = (char *)"python3";
    args[i++] = path;
    for (int j = 1; j < argc; j++)
        args[i++] = argv[j];
    args[i] = NULL;

    execvp("python3", args);
    perror("python3");
    unlink(path);
    return 127;
}

// Loaded into sic with LD_PRELOAD. Counts everything that changes a file, and kills the server at a chosen one, or refuses some.
// KILL_AT names a file with ten u64: how many changes there were, the one to die at (0 for none), how, which kind it was, and the server's number.
// Then whether it's only stopped there, so that somebody can take the disk away before it's killed, and whether only files of indexes count, and with 2 only what
// comes after the next new manifest, with 3 after the note that a join begins or ends.
// With an error, nothing dies: from the chosen change on so many are refused with it, only syncs or only others if `which` is 1 or 2.
// BOOT names a file that's read instead of the number that Linux gives each start of the machine.
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
struct control { _Atomic uint64_t count, target, how, what, pid, stay, only, error, left, which; };
static struct control none, *c = &none;
enum { GO_ON, HALF, DO_IT, REFUSE };
enum { BEFORE = 1, AFTER, TORN };
#define REAL(name) static __typeof__(name) *real; if (!real) real = dlsym(RTLD_NEXT, #name)

__attribute__((constructor)) static void start(void) {
    const char *path = getenv("KILL_AT"); char line[4096]; int serves = 0;
    if (!path) return;
    // sic starts itself again with --kept. The process above that one only watches.
    int f = open("/proc/self/cmdline", O_RDONLY); ssize_t n = read(f, line, sizeof line - 1); close(f); line[n < 0 ? 0 : n] = 0;
    for (char *a = line; a < line + n; a += strlen(a) + 1) serves |= !strncmp(a, "--kept", 6);
    if (!serves) return;
    f = open(path, O_RDWR); void *m = mmap(0, 4096, PROT_READ | PROT_WRITE, MAP_SHARED, f, 0); close(f);
    if (m != MAP_FAILED) c = m, c->pid = getpid();
}
static void die(void) { int s = c->stay ? SIGSTOP : SIGKILL; kill(getppid(), s); kill(getpid(), s); for (;;) pause(); }
static int of_index(int fd, const char *path) {
    char link[64], name[4096];
    if (path) return strstr(path, "/indexes/") != 0;
    snprintf(link, sizeof link, "/proc/self/fd/%d", fd); ssize_t n = readlink(link, name, sizeof name - 1); name[n < 0 ? 0 : n] = 0;
    return strstr(name, "/indexes/") != 0;
}
static int step(char kind, int fd, const char *path) {
    if (c == &none || (c->only && !of_index(fd, path))) return GO_ON;
    // The name of the manifest itself is the first that counts.
    if (c->only > 1) {
        const char *name = path ? strrchr(path, '/') : 0;
        if (kind != 'r' || !name || strcmp(name, c->only == 2 ? "/manifest" : "/joining")) return GO_ON;
        c->only = 1;
    }
    uint64_t n = atomic_fetch_add(&c->count, 1) + 1;
    if (c->error) {
        // What gives room back is never refused.
        if (n < c->target || kind == 'u' || (c->which == 1 && kind != 's') || (c->which == 2 && kind == 's')) return GO_ON;
        for (uint64_t left = c->left; left;) if (atomic_compare_exchange_weak(&c->left, &left, left - 1)) { errno = c->error; return REFUSE; }
        return GO_ON;
    }
    if (n != c->target) return GO_ON;
    c->what = kind;
    if (c->how == BEFORE) die();
    return c->how == TORN && kind == 'w' ? HALF : DO_IT;
}
static int file(int fd) { struct stat s; return fd > 2 && !fstat(fd, &s) && S_ISREG(s.st_mode); }
#define DO(kind, fd, path, call) int s_ = step(kind, fd, path); if (s_ == REFUSE) return kind == 'a' ? errno : -1; __typeof__(call) r_ = call; if (s_ != GO_ON) die(); return r_
static const char *instead(const char *p) { const char *b = getenv("BOOT"); return b && !strcmp(p, "/proc/sys/kernel/random/boot_id") ? b : p; }
ssize_t write(int fd, const void *b, size_t n) { REAL(write); if (c == &none || !file(fd)) return real(fd, b, n); DO('w', fd, 0, real(fd, b, s_ == HALF ? n / 2 : n)); }
ssize_t pwrite(int fd, const void *b, size_t n, off_t at) { REAL(pwrite); DO('w', fd, 0, real(fd, b, s_ == HALF ? n / 2 : n, at)); }
int fsync(int fd) { REAL(fsync); DO('s', fd, 0, real(fd)); }
int fdatasync(int fd) { REAL(fdatasync); DO('s', fd, 0, real(fd)); }
int ftruncate(int fd, off_t n) { REAL(ftruncate); DO('t', fd, 0, real(fd, n)); }
int rename(const char *a, const char *b) { REAL(rename); DO('r', -1, b, real(a, b)); }
int renameat(int x, const char *a, int y, const char *b) { REAL(renameat); DO('r', -1, b, real(x, a, y, b)); }
int link(const char *a, const char *b) { REAL(link); DO('l', -1, b, real(a, b)); }
int unlink(const char *a) { REAL(unlink); DO('u', -1, a, real(a)); }
int unlinkat(int d, const char *a, int f) { REAL(unlinkat); DO('u', -1, a, real(d, a, f)); }
int rmdir(const char *a) { REAL(rmdir); DO('u', -1, a, real(a)); }
int mkdir(const char *a, mode_t m) { REAL(mkdir); DO('d', -1, a, real(a, m)); }
int mkdirat(int d, const char *a, mode_t m) { REAL(mkdirat); DO('d', -1, a, real(d, a, m)); }
ssize_t copy_file_range(int a, off_t *x, int b, off_t *y, size_t n, unsigned f) { REAL(copy_file_range); DO('c', b, 0, real(a, x, b, y, n, f)); }
int posix_fallocate(int fd, off_t a, off_t n) { REAL(posix_fallocate); DO('a', fd, 0, real(fd, a, n)); }
int open(const char *p, int f, ...) { REAL(open); va_list v; va_start(v, f); mode_t m = va_arg(v, int); va_end(v); if (!(f & O_CREAT)) return real(instead(p), f, m); DO('o', -1, p, real(p, f, m)); }
int openat(int d, const char *p, int f, ...) { REAL(openat); va_list v; va_start(v, f); mode_t m = va_arg(v, int); va_end(v); if (!(f & O_CREAT)) return real(d, instead(p), f, m); DO('o', -1, p, real(d, p, f, m)); }

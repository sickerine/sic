// Loaded into sic with LD_PRELOAD. Counts everything that changes a file, and kills the server at a chosen one.
// KILL_AT names a file with five u64: how many changes there were, the one to die at (0 for none), how, which kind it was, and the server's number.
#define _GNU_SOURCE
#include <dlfcn.h>
#include <fcntl.h>
#include <signal.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
struct control { _Atomic uint64_t count, target, how, what, pid; };
static struct control none, *c = &none;
enum { GO_ON, HALF, DO_IT };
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
static void die(void) { kill(getppid(), SIGKILL); kill(getpid(), SIGKILL); pause(); }
static int step(char kind) {
    if (c == &none) return GO_ON;
    uint64_t n = atomic_fetch_add(&c->count, 1) + 1;
    if (n != c->target) return GO_ON;
    c->what = kind;
    if (c->how == BEFORE) die();
    return c->how == TORN && kind == 'w' ? HALF : DO_IT;
}
static int file(int fd) { struct stat s; return fd > 2 && !fstat(fd, &s) && S_ISREG(s.st_mode); }
#define DO(kind, call) int s_ = step(kind); __typeof__(call) r_ = call; if (s_ != GO_ON) die(); return r_
ssize_t write(int fd, const void *b, size_t n) { REAL(write); if (c == &none || !file(fd)) return real(fd, b, n); DO('w', real(fd, b, s_ == HALF ? n / 2 : n)); }
ssize_t pwrite(int fd, const void *b, size_t n, off_t at) { REAL(pwrite); DO('w', real(fd, b, s_ == HALF ? n / 2 : n, at)); }
int fsync(int fd) { REAL(fsync); DO('s', real(fd)); }
int fdatasync(int fd) { REAL(fdatasync); DO('s', real(fd)); }
int ftruncate(int fd, off_t n) { REAL(ftruncate); DO('t', real(fd, n)); }
int rename(const char *a, const char *b) { REAL(rename); DO('r', real(a, b)); }
int renameat(int x, const char *a, int y, const char *b) { REAL(renameat); DO('r', real(x, a, y, b)); }
int link(const char *a, const char *b) { REAL(link); DO('l', real(a, b)); }
int unlink(const char *a) { REAL(unlink); DO('u', real(a)); }
int unlinkat(int d, const char *a, int f) { REAL(unlinkat); DO('u', real(d, a, f)); }
int rmdir(const char *a) { REAL(rmdir); DO('u', real(a)); }
int mkdir(const char *a, mode_t m) { REAL(mkdir); DO('d', real(a, m)); }
int mkdirat(int d, const char *a, mode_t m) { REAL(mkdirat); DO('d', real(d, a, m)); }
ssize_t copy_file_range(int a, off_t *x, int b, off_t *y, size_t n, unsigned f) { REAL(copy_file_range); DO('c', real(a, x, b, y, n, f)); }
int posix_fallocate(int fd, off_t a, off_t n) { REAL(posix_fallocate); DO('a', real(fd, a, n)); }
int open(const char *p, int f, ...) { REAL(open); va_list v; va_start(v, f); mode_t m = va_arg(v, int); va_end(v); if (!(f & O_CREAT)) return real(p, f, m); DO('o', real(p, f, m)); }
int openat(int d, const char *p, int f, ...) { REAL(openat); va_list v; va_start(v, f); mode_t m = va_arg(v, int); va_end(v); if (!(f & O_CREAT)) return real(d, p, f, m); DO('o', real(d, p, f, m)); }

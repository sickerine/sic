"""What a process used, and files out of the cache, on a Mac without being root."""
import ctypes, os, subprocess, threading, time

libc = ctypes.CDLL(None, use_errno=True)
libc.mmap.restype = ctypes.c_void_p
libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_longlong]
libc.msync.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
libc.mach_timebase_info.argtypes = [ctypes.c_void_p]
_base = (ctypes.c_uint32 * 2)()
libc.mach_timebase_info(_base)
NAMES = ("user system idle_wakeups interrupts pageins wired resident footprint start exit child_user child_system child_idle "
         "child_interrupts child_pageins child_elapsed read written q0 q1 q2 q3 q4 q5 q6 billed serviced logical_writes "
         "peak_footprint instructions cycles energy1 energy2 interval_peak runnable").split()


def usage(pid):
    """rusage_info_v4 of a process: cpu seconds, bytes read from disk, memory now and at its peak."""
    raw = (ctypes.c_uint64 * (2 + len(NAMES)))()
    if libc.proc_pid_rusage(pid, 4, raw):
        return None
    u = dict(zip(NAMES, raw[2:]))
    u["cpu"] = (u["user"] + u["system"]) * _base[0] / _base[1] / 1e9
    return u


def family(pid):
    """A process and everything it started."""
    pairs = [tuple(map(int, l.split())) for l in subprocess.check_output(["ps", "-axo", "pid=,ppid="], text=True).splitlines()]
    found = [pid]
    for p in found:
        found += [c for c, parent in pairs if parent == p]
    return found


class Watch:
    """Follows a family of processes: `cpu` seconds, `peak` memory that isn't files, `resident` with files at most."""

    def __init__(self, pid):
        self.pid, self.each, self.resident, self.over = pid, {}, 0, False
        self.look()
        threading.Thread(target=self.follow, daemon=True).start()

    def look(self):
        now = 0
        for p in family(self.pid) if not self.each or time.time() % 2 < 0.2 else list(self.each):
            if u := usage(p):
                self.each[p] = u
                now += u["resident"]
        self.resident = max(self.resident, now)

    def follow(self):
        while not self.over:
            self.look()
            time.sleep(0.1)

    def read(self):
        return sum(u["read"] for p in self.each if (u := usage(p)))

    def result(self):
        self.look()
        return {"cpu": sum(u["cpu"] for u in self.each.values()), "peak": sum(u["peak_footprint"] for u in self.each.values()),
                "resident": self.resident}


def files(folder):
    return [os.path.join(d, f) for d, _, fs in os.walk(folder) for f in fs if not os.path.islink(os.path.join(d, f))]


def sizes(paths):
    """Bytes on disk of each file, with files that have several names counted once."""
    found, seen = {}, set()
    for p in paths:
        try:
            s = os.stat(p)
        except FileNotFoundError:
            continue
        if s.st_ino not in seen:
            seen.add(s.st_ino)
            found[p] = s.st_blocks * 512
    return found


def evict(paths):
    """Drops the files from the cache, also where a process has them mapped."""
    for p in paths:
        try:
            size, f = os.path.getsize(p), os.open(p, os.O_RDONLY)
        except (FileNotFoundError, PermissionError):
            continue
        if size:
            at = libc.mmap(None, size, 1, 1, f, 0)
            if at != ctypes.c_void_p(-1).value:
                libc.msync(at, size, 0x10 | 2)
                libc.munmap(at, size)
        os.close(f)

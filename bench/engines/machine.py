"""Gives a process its own control group on Linux, to limit its memory and see what it used, and takes files out of the cache.

Needs root and control groups of version 2. With LOOSE=1 it needs neither, but then nothing limits the memory. Which cores it gets is up to `taskset` around everything.
"""
import ctypes, os, re, signal, threading, time

MEMORY = int(os.environ.get("MEMORY", 8 << 30))
FEW = 1 << 17  # bytes of an index that a server may always have in use
PARENT = os.environ.get("CGROUP", "/sys/fs/cgroup")  # a group that isn't managed by anyone else, or the top one
libc = ctypes.CDLL(None, use_errno=True)
libc.syscall.restype = ctypes.c_long


def now():
    """Seconds, by the processor's own counter. The other clocks can be made to run faster or slower to agree with a time server;
    the Linux these tables were measured on had them 10% fast."""
    return time.clock_gettime(time.CLOCK_MONOTONIC_RAW)


class Group:
    """Holds a process and everything it starts: at most MEMORY, cached files included, and nothing swapped out."""

    def __init__(self, name):
        # With the process in its name, so that two measurements at once don't share one.
        self.path = f"{PARENT}/engines-{name}-{os.getpid()}"
        with open(PARENT + "/cgroup.subtree_control", "w") as f:
            f.write("+memory +io")
        os.makedirs(self.path, exist_ok=True)
        self.write("memory.max", MEMORY), self.write("memory.swap.max", 0)
        self.write("memory.low", MEMORY)  # other groups give up their cached files first
        self.peak, self.over = 0, False
        threading.Thread(target=self.follow, daemon=True).start()

    def write(self, file, value):
        with open(f"{self.path}/{file}", "w") as f:
            f.write(str(value))

    def text(self, file):
        with open(f"{self.path}/{file}") as f:
            return f.read()

    def enter(self):
        """For `preexec_fn`: the process starts inside the group."""
        self.write("cgroup.procs", 0)

    def follow(self):
        while not self.over:
            try:
                self.look()
            except OSError:
                return
            time.sleep(0.05)

    def look(self):
        """Memory that isn't files is only counted at this moment, so it's looked at many times a second."""
        s = dict(l.split() for l in self.text("memory.stat").splitlines())
        self.peak = max(self.peak, int(s["anon"]) + int(s["shmem"]))

    def cpu(self):
        return int(re.search(r"usage_usec (\d+)", self.text("cpu.stat"))[1]) / 1e6

    def read(self):
        """Bytes read from the disk so far, and in how many reads."""
        text = self.text("io.stat")
        return [sum(map(int, re.findall(rf"{name}=(\d+)", text))) for name in ("rbytes", "rios")]

    def faults(self):
        """How often a page of a file had to come from the disk so far."""
        return int(re.search(r"^pgmajfault (\d+)", self.text("memory.stat"), re.M)[1])

    def result(self):
        """Processor seconds, the most memory that isn't files, and the most with cached files."""
        self.look()
        return {"cpu": self.cpu(), "peak": self.peak, "resident": int(self.text("memory.peak"))}

    def processes(self):
        return list(map(int, self.text("cgroup.procs").split()))

    def close(self):
        """Ends what still runs in the group and removes it."""
        self.over = True
        self.write("cgroup.kill", 1)
        while self.processes():
            time.sleep(0.01)
        for _ in range(200):
            try:
                return os.rmdir(self.path)
            except OSError:
                time.sleep(0.01)


class Loose:
    """Does what Group does where control groups can't be made: sessions of its own, whose processes are looked up. No limits, and
    nothing about reads."""

    def __init__(self, name):
        self.born, self.tell = os.pipe()
        os.set_blocking(self.born, False)
        self.sessions, self.peak, self.over, self.one = set(), 0, False, threading.Lock()
        threading.Thread(target=self.follow, daemon=True).start()

    def enter(self):
        os.setsid()
        os.write(self.tell, b"%d " % os.getpid())

    def stats(self):
        """What /proc says of each process: its number, and its time with that of the children it waited for."""
        with self.one:
            try:
                self.sessions |= set(map(int, os.read(self.born, 4096).split()))
            except BlockingIOError:
                pass
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                x = open(f"/proc/{pid}/stat").read().rpartition(")")[2].split()
            except OSError:
                continue
            if int(x[3]) in self.sessions and x[0] not in "ZX":
                yield int(pid), sum(map(int, x[11:15])) / os.sysconf("SC_CLK_TCK")

    def processes(self):
        return [pid for pid, _ in self.stats()]

    def cpu(self):
        return sum(t for _, t in self.stats())

    def look(self):
        now_ = 0
        for pid in self.processes():
            try:
                now_ += sum(int(line.split()[1]) << 10 for line in open(f"/proc/{pid}/status") if line.startswith(("RssAnon", "RssShmem")))
            except OSError:
                pass
        self.peak = max(self.peak, now_)

    def follow(self):
        while not self.over:
            self.look()
            time.sleep(0.5)

    def result(self):
        self.look()
        return {"cpu": self.cpu(), "peak": self.peak, "resident": self.peak}

    def close(self):
        self.over = True
        while left := self.processes():
            for pid in left:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            time.sleep(0.01)
        os.close(self.tell)


if os.environ.get("LOOSE"):
    Group = Loose


def io(group):
    """What /proc says each of the group's processes has read and written. It's there without control groups too."""
    for pid in group.processes():
        try:
            yield {k: int(x) for k, x in (line.split(": ") for line in open(f"/proc/{pid}/io").read().splitlines())}
        except PermissionError:
            raise SystemExit("may not read what the engine writes: run as root with all rights, or as the same user as the engine")
        except OSError:
            pass


def written(group):
    """Bytes its processes had written to the disk, less those of files removed before."""
    return sum(x["write_bytes"] - x["cancelled_write_bytes"] for x in io(group))


def loaded(group):
    """Bytes its processes had read from the disk, also through mapped files."""
    return sum(x["read_bytes"] for x in io(group))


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


class Part(ctypes.Structure):
    _fields_ = [("start", ctypes.c_size_t), ("size", ctypes.c_size_t)]


def unmap(pid, numbers):
    """Takes the pages of files, given by their inode numbers, away from a process that has them mapped. It keeps the mapping."""
    try:
        lines = open(f"/proc/{pid}/maps").read().splitlines()
        handle = os.pidfd_open(pid)
    except OSError:
        return
    for line in lines:
        at = line.split(maxsplit=5)
        if len(at) == 6 and at[4] in numbers:
            start, end = (int(x, 16) for x in at[0].split("-"))
            while start < end:
                part = Part(start, min(end - start, 1 << 30))
                libc.syscall(440, handle, ctypes.byref(part), ctypes.c_size_t(1), 21, 0)  # process_madvise, MADV_PAGEOUT
                start += part.size
    os.close(handle)


def cached(f):
    """Bytes of an open file that are in the cache."""
    whole, seen = (ctypes.c_uint64 * 2)(0, 0), (ctypes.c_uint64 * 5)()
    libc.syscall(451, f, whole, seen, 0)  # cachestat
    return seen[0] * 4096


def cached_by_kind(folder):
    """The same for all files in a folder, added up by what their names end with."""
    out = {}
    for p in files(folder):
        try:
            f = os.open(p, os.O_RDONLY)
        except OSError:
            continue
        kind = os.path.splitext(p)[1] or os.path.basename(p)
        out[kind] = out.get(kind, 0) + cached(f)
        os.close(f)
    return out


def programs(group, numbers):
    """Open files for all that the group's processes have mapped but for the files with these inode numbers: programs and libraries."""
    found = {}
    for pid in group.processes():
        try:
            lines = open(f"/proc/{pid}/maps").read().splitlines()
        except OSError:
            continue
        for at in (line.split(maxsplit=5) for line in lines):
            if len(at) == 6 and at[5].startswith("/") and not at[5].startswith("/dev/") and at[4] not in numbers and (at[3], at[4]) not in found:
                try:
                    # By way of the process, since it may see other folders than we do.
                    f = os.open(f"/proc/{pid}/map_files/" + "-".join(f"{int(x, 16):x}" for x in at[0].split("-")), os.O_RDONLY)
                except OSError:
                    continue
                found[at[3], at[4]] = f
    return list(found.values())


def evict(folder, group=None):
    """Drops the files in a folder from the cache, also where a process of the group has them mapped. Returns bytes left. With a group
    it stops everything if that's more than a few pages, for what comes next wouldn't be a search with nothing in memory.

    Call it without a group before a server starts too: what's in the cache by then belongs to another group, which can't give it up."""
    paths = files(folder)
    numbers = {str(os.stat(p).st_ino) for p in paths if os.path.exists(p)}
    for again in range(3):
        for pid in group.processes() if group else []:
            unmap(pid, numbers)
        left = drop(paths, not again)
        if not left:
            return 0
    if group and left > FEW:
        # Pages that are mapped twice stay with their process, but not if their whole group has to give up memory. The program would go
        # too, and reading that again isn't part of a search, so it's put back.
        kept = programs(group, numbers)
        for pid in group.processes():
            try:
                with open(f"/proc/{pid}/clear_refs", "w") as f:
                    f.write("1")
            except OSError:
                pass
        for _ in range(50):  # one round isn't enough for a server that has just answered many questions
            try:
                group.write("memory.reclaim", 1 << 28)
            except OSError:
                pass  # says that there was less than that
            left = drop(paths)
            if left <= FEW:
                break
        for f in kept:
            while os.read(f, 1 << 20):
                pass
            os.close(f)
        if left > FEW:
            raise SystemExit(f"{left / 1e6:,.1f} MB of {folder} stay in memory. Does another program have these files open? Then use a copy of its own.")
    return left


def drop(paths, sync=False):
    """Drops what no process has mapped, and returns the bytes left."""
    left = 0
    for p in paths:
        try:
            f = os.open(p, os.O_RDONLY)
        except OSError:
            continue
        if sync:
            os.fdatasync(f)
        os.posix_fadvise(f, 0, 0, os.POSIX_FADV_DONTNEED)
        left += cached(f)
        os.close(f)
    return left

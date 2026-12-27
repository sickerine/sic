#!/usr/bin/env python3
"""Who used the disk while something was measured. Cores and memory can be kept apart, a disk is shared by the whole computer.

    disk.py watch FILE GROUP...      every 10 s a line in FILE, until it's ended: how much the control groups named, and the one
                                     this runs in, read and wrote, how much everybody else did, and how long anyone waited for it
    disk.py judge FILE START END     what others did between two times (seconds since 1970). Fails if that was too much:
                                     over 60 MB/s on average, or over 20 if something had to wait for the disk more
                                     than 5% of the time. That may well have waited for what it wrote itself
"""
import json, re, sys, time
import machine


def everyone():
    """Bytes read and written so far on all disks."""
    lines = [l.split() for l in open("/proc/diskstats")]
    return [sum(int(l[at]) for l in lines if not l[2].startswith(("loop", "ram"))) * 512 for at in (5, 9)]


def used(group):
    """The same for one group, without loop devices (7), whose bytes are also counted for the disk below."""
    try:
        text = open(group + "/io.stat").read()
    except OSError:
        return [0, 0]
    return [sum(int(n) for at, n in re.findall(rf"^(\d+):.*?{kind}=(\d+)", text, re.M) if at not in ("1", "7")) for kind in ("rbytes", "wbytes")]


def waited():
    return int(re.search(r"some.*total=(\d+)", open("/proc/pressure/io").read())[1]) / 1e6


def watch(file, groups):
    own = "/sys/fs/cgroup" + open("/proc/self/cgroup").read().split("::")[1].strip()
    groups = [own] + groups
    began, last, all, wait, ours = machine.now(), {g: used(g) for g in groups}, everyone(), waited(), [0, 0]
    while True:
        # A group is gone with its counts once its process ends, so they are read often.
        time.sleep(0.5)
        for g in groups:
            new = used(g)
            ours = [o + (n - l if n >= l else n) for o, n, l in zip(ours, new, last[g])]
            last[g] = new
        if (took := machine.now() - began) < 10:
            continue
        now, waiting = everyone(), waited()
        others = [max(0, n - a - o) for n, a, o in zip(now, all, ours)]
        with open(file, "a") as f:
            print(json.dumps({"at": int(time.time()), "seconds": round(took, 2), "ours": ours, "others": others,
                              "waited": round((waiting - wait) / took, 3)}), file=f)
        began, all, wait, ours = began + took, now, waiting, [0, 0]


def judge(file, start, end):
    lines = [l for l in map(json.loads, open(file)) if start <= l["at"] - l["seconds"] / 2 <= end]
    if not lines:
        raise SystemExit("nothing was written down for that time")
    seconds, rates = sum(l["seconds"] for l in lines), [sum(l["others"]) / l["seconds"] for l in lines]
    ours, others = (sum(sum(l[who]) for l in lines) / seconds for who in ("ours", "others"))
    waited = sum(l["waited"] * l["seconds"] for l in lines) / seconds
    disturbed = others > 60e6 or others > 20e6 and waited > 0.05
    print(json.dumps({"disturbed": disturbed, "ours MB/s": round(ours / 1e6, 1), "others MB/s": round(others / 1e6, 1), "most MB/s": round(max(rates) / 1e6, 1),
                      "waited": round(waited, 3)}))
    sys.exit(disturbed)


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["watch", file, *groups]:
            watch(file, groups)
        case ["judge", file, start, end]:
            judge(file, int(start), int(end))
        case _:
            sys.exit(__doc__)

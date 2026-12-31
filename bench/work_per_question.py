"""Server work on one settled store. One client, 20 IDs, same questions in each order."""
from contextlib import ExitStack
import glob, os, struct
import numpy as np
from bench import processes
from count import opened


def count(engine, asked, order, file):
    events = {"instructions": 1, "cycles": 0, "branch_misses": 5, "cache_misses": 3}
    ways = engine.ways()
    names = ["words", "all", "questions"]
    data = np.zeros((3, len(names), len(asked), len(events)), dtype=np.int64)
    totals = np.zeros((len(names), len(asked)), dtype=np.int64)
    with ExitStack() as stack:
        def attach(event, task):
            fd = opened(event, True, int(os.path.basename(task)))
            stack.callback(os.close, fd)
            return fd

        tasks = [t for pid in processes(engine.process) for t in glob.glob(f"/proc/{pid}/task/*")]
        counters = [[attach(event, t) for t in tasks] for event in events.values()]

        def sample():
            return np.array([sum(struct.unpack("Q", os.read(fd, 8))[0] for fd in group) for group in counters])

        for turn in range(3):
            for at, i in enumerate(order):
                for index in range(3):
                    k = (index + at + turn) % 3
                    path, body = ways[names[k]](asked[i])
                    body["limit"] = 20
                    before = sample()
                    reply = engine.http.ask("POST", path, body)
                    data[turn, k, i] = sample() - before
                    engine.result(reply)
                    totals[k, i] = reply["estimatedTotalHits"]
            print("user counters", turn, names, list(events), data[turn].sum(axis=1).tolist(), flush=True)
        assert (data[:, :, :, :2].sum(axis=2) > 0).all()
        np.savez_compressed(file, counts=data, totals=totals, ways=names, events=list(events))

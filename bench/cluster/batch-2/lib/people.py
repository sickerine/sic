"""Many people who search at once: a process sends searches at moments drawn beforehand, whether earlier ones are answered or not.

The time of an answer counts from the moment it was meant to be asked, so a server that falls behind can't hide it."""
import collections, multiprocessing, os, random, selectors, socket, time
from engines import now

SPAWN = multiprocessing.get_context("spawn")
GIVE_UP = 10  # seconds after which nobody waits any longer
MOST = 256    # connections of all together. They're there before the first search: opened under load, some would wait a second for the system to try again


class Line:
    """A connection with at most one question under way."""

    def __init__(self, port):
        self.socket = socket.create_connection(("127.0.0.1", port), 10)
        self.socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.fileno, self.got, self.due, self.whole = self.socket.fileno, b"", 0, None

    def ask(self, request, due):
        self.got, self.due, self.whole = b"", due, None
        self.socket.sendall(request)

    def read(self):
        """The status once the answer is there, else None."""
        part = self.socket.recv(1 << 18)
        if not part:
            raise ConnectionError("closed")
        self.got += part
        if self.whole is None and (end := self.got.find(b"\r\n\r\n")) >= 0:
            head = self.got[:end].lower()
            at = head.find(b"content-length:")
            self.whole = end + 4 + int(head[at + 15:].split(b"\r\n")[0]) if at >= 0 else 0
        if self.whole and len(self.got) >= self.whole or self.whole == 0 and self.got.endswith(b"0\r\n\r\n"):
            return int(self.got[9:12])


def asks(port, requests, seed, rate, warm, seconds, cores, most, ready, out):
    """Asks `rate` questions a second. Only those due after `warm` seconds count."""
    try:
        os.sched_setaffinity(0, cores)
        chance, at, due = random.Random(seed), 0, []
        while (at := at + chance.expovariate(rate)) < warm + seconds:
            due.append(at)
        picked = [chance.choice(requests) for _ in due]
        lines, idle, busy = selectors.EpollSelector(), collections.deque(), set()

        def open_one():
            line = Line(port)
            lines.register(line, selectors.EVENT_READ)
            idle.append(line)
        for _ in range(most):
            open_one()
            time.sleep(0.001)
        took, bad, i = [], 0, 0
        ready.wait()
        start, spent = now(), time.process_time()
        while i < len(due) or busy:
            t = now() - start
            if t > warm + seconds + GIVE_UP:
                break
            while i < len(due) and due[i] <= t and (idle or len(busy) < most):
                if not idle:
                    open_one()
                # The one that has rested longest, so that none is closed for doing nothing.
                line = idle.popleft()
                try:
                    line.ask(picked[i], due[i])
                except OSError:
                    # Closed at this very moment: the next one asks it.
                    lines.unregister(line), line.socket.close()
                    continue
                busy.add(line)
                i += 1
            wait = due[i] - (now() - start) if i < len(due) and len(busy) < most else 0.2
            for key, _ in lines.select(max(0, min(wait, 0.2))):
                line = key.fileobj
                try:
                    status = line.read()
                except OSError:
                    status = 0
                if status is None:
                    continue
                if line not in busy:
                    # The server has closed one that rested.
                    idle.remove(line), lines.unregister(line), line.socket.close()
                    continue
                busy.discard(line)
                if line.due >= warm:
                    took.append(now() - start - line.due)
                    bad += status != 200
                if status:
                    idle.append(line)
                else:
                    lines.unregister(line), line.socket.close()
        # Whoever got no answer in time counts as one that failed.
        lost = sum(line.due >= warm for line in busy) + sum(d >= warm for d in due[i:])
        out.put((took, bad, lost, (time.process_time() - spent) / (now() - start), now() - start))
    except BaseException as e:
        out.put(repr(e))


def closed(port, requests, seed, seconds, cores, ready, out):
    """One who asks again as soon as the answer is there."""
    try:
        os.sched_setaffinity(0, cores)
        chance, line, n = random.Random(seed), Line(port), 0
        line.socket.settimeout(120)
        ready.wait()
        start = now()
        while now() - start < seconds:
            line.ask(chance.choice(requests), 0)
            while (status := line.read()) is None:
                pass
            if status != 200:
                raise RuntimeError(f"{status} {line.got[-600:]!r}")
            n += 1
        out.put(n / (now() - start))
    except BaseException as e:
        out.put(repr(e))


def together(what, many, *args):
    ready, out = SPAWN.Barrier(many), SPAWN.Queue()
    people = [SPAWN.Process(target=what, args=(*args[:2], args[2] + i, *args[3:], ready, out)) for i in range(many)]
    [p.start() for p in people]
    try:
        told = [out.get(timeout=600) for _ in people]
    finally:
        [p.kill() for p in people]
        [p.join() for p in people]
    if wrong := [t for t in told if isinstance(t, str)]:
        raise RuntimeError(wrong[0])
    return told


def at_rate(port, requests, seed, rate, warm, seconds, cores):
    """What happens at so many questions a second."""
    many = max(1, min(len(cores), int(rate / 50) + 1))
    told = together(asks, many, port, requests, seed, rate / many, warm, seconds, cores, max(8, round(min(rate, MOST) / many)))
    took = sorted(x * 1000 for t in told for x in t[0])
    lost = sum(t[1] + t[2] for t in told)
    late = took + [GIVE_UP * 1000] * sum(t[2] for t in told)
    at = lambda q: round(late[min(len(late) - 1, int(len(late) * q))], 1) if late else None
    return {"rate": rate, "asked": len(late), "failed": lost, "p50": at(0.5), "p95": at(0.95), "p99": at(0.99), "clients_busy": round(max(t[3] for t in told), 2), "seconds": max(t[4] for t in told)}


def warmed(port, requests, seed, seconds, cores, many=16):
    """Answers a second with `many` who ask all the time."""
    return sum(together(closed, many, port, requests, seed, seconds, cores))

"""Counts one round of every program NAME... in DATA: steps.py DATA NAME... Prints thousands of instructions of each kind, a column for each."""
import concurrent.futures, os, random, sys
import count
def one(name, data, servers, places):
    os.sched_setaffinity(0, places)
    plan, files, asked = count.prepared(name, data)
    whole, late = count.others(name, files, asked, random.Random(2))
    return [count.run(s, plan, files, asked, whole, late) for s in servers]
if __name__ == "__main__":
    os.environ["MEILI_EXPERIMENTAL_ASK"] = "true"
    data, *names = sys.argv[1:]
    p = sorted(os.sched_getaffinity(0)); servers = [os.path.abspath(n) for n in names]
    with concurrent.futures.ProcessPoolExecutor(2) as pool:
        jobs = {n: pool.submit(one, n, data, servers, q) for n, q in zip(count.YEARS, (p[:2], p[2:4]))}
        print("thousands of instructions", *names)
        for n, job in jobs.items():
            found = job.result()
            for kind in found[0]: print(f"{n[:7]:8}{kind:18}" + "".join(f"{f[kind][0] / 1000:12,.0f}" for f in found))
    print("More than 2% worse: see above", flush=True)

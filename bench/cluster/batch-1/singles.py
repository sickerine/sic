"""singles.py TOOLS WORK STORES RESULT BASE NEW [PROGRAM...]: counts the searches that a check found over 5% dearer again, with these programs, each in a kept store of its own format.

RESULT is the check's result.json. BASE and the PROGRAMs get the store that the check asked BASE in, NEW the one it asked NEW in, or else the one of its format that was finished last. WORK/result.txt has a line a search, WORK/singles.json every count. It ends with 1 if NEW is still over 5% dearer somewhere or a reply differs."""
import json, os, subprocess, sys
from pathlib import Path

bench, work, stores, result, *servers = sys.argv[1:]
sys.path[:0] = [bench, bench + "/engines"]
from bring import bring
from candidate import LEAST, SINGLE, chosen, format_of, judged
from count import opened
from grow import processor, write
from large import compared, small

ROUNDS = 6


def main():
    work_, os.environ["MEILI_EXPERIMENTAL_ASK"] = Path(work), "true"
    work_.mkdir(parents=True, exist_ok=True)
    os.close(opened(1, True))  # It ends here if there are no counters.
    before = json.loads(Path(result).read_text())
    pair, writers = before["warm"], [one["program"] for one in before["loads"]]
    _, _, single = judged(pair)
    which = sorted((n for n in single if single[n] > SINGLE), key=lambda n: -single[n])
    if not which:
        raise SystemExit("the check found no search over 5% dearer")
    asked, names, places, abouts = [pair["questions"][n] for n in which], [Path(s).name[:8] for s in servers], [], []
    for i, server in enumerate(servers):
        kind = format_of(server, work_)
        kept, _ = chosen(Path(stores), kind, [writers[-1 if i == 1 else 0]])
        if not kept:
            raise SystemExit(f"no kept store of the format {kind}, which {Path(server).name[:8]} needs")
        here = work_ / kept.parent.name
        if not here.exists():
            bring(kept.resolve(), here, minutes=15)
            rested = json.loads((kept / "at-rest.json").read_text())
            abouts.append(f"{kept.parent.name}: {kind}, {rested['documents']:,} papers, {rested['segments']} segments, written by {rested.get('written by', '?')}")
        places.append(str(here / "data"))
    said = [" ".join(line for line in subprocess.run([s, "--version"], capture_output=True, text=True).stdout.splitlines() if "built with" in line) or "BUILT WITHOUT --lto" for s in servers]
    known, different = {name: [[] for _ in asked] for name in names}, {}
    for turn in range(ROUNDS):
        for i in range(1, len(servers)):
            one = compared([servers[0], servers[i]], [places[0], places[i]], work_ / "pair", asked, {"searchCutoffMs": 600_000}, turn)
            for n in range(len(asked)):
                for side, name in ((0, names[0]), (1, names[i])):
                    known[name][n].append((one["faults"][n][side] > 0, one["counts"][n][side]))
            for d in one["different"]:
                different[names[i], d["question"]] = d["what"]
        write(work_ / "singles.json", json.dumps({"names": names, "built": said, "searches": asked, "then": [single[n] for n in which], "counts": known}, ensure_ascii=False))
    best = {name: [min(some)[1] for some in rows] for name, rows in known.items()}
    late = sum(min(some)[0] for rows in known.values() for some in rows)
    change = lambda name, n: (best[name][n] / best[names[0]][n] - 1) * 100
    over = {name: [n for n in range(len(asked)) if change(name, n) > SINGLE and best[name][n] - best[names[0]][n] > LEAST] for name in names[1:]}
    out = ["LEVEL: none of the " + f"{len(asked)} searches is over {SINGLE}% dearer with {names[1]} any more" if not over[names[1]] else f"STILL DEARER: {len(over[names[1]])} of {len(asked)} searches are over {SINGLE}% with {names[1]}",
           f"against {names[0]}; {processor()}; the lowest of {ROUNDS} rounds, everything in memory", *abouts,
           *(f"{name}: {how}" + (f", {len(over[name])} over {SINGLE}%, all together {(sum(best[name]) / sum(best[names[0]]) - 1) * 100:+.1f}%" if name in over else "") for name, how in zip(names, said)),
           "replies: " + ("; ".join(f"{name} DIFFERS in {what}: {small(asked[n][1])}"[:120] for (name, n), what in list(different.items())[:4]) or "all the same in IDs, order, scores and totals")]
    if late:
        out.append(f"{late} counts had pages missing in every round and are too high")
    out += ["", "% then (the check) | " + " | ".join(names[1:]) + f" | millions with {names[0]} -> {names[1]} | search"]
    for n, (kind, body) in enumerate(asked):
        out.append(f"{single[which[n]]:+6.1f} | " + " | ".join(f"{change(name, n):+6.1f}" for name in names[1:]) + f" | {best[names[0]][n] / 1e6:,.2f} -> {best[names[1]][n] / 1e6:,.2f} | {kind} {small(body)}")
    out = [line[:170] for line in out][:50]
    write(work_ / "result.txt", "\n".join(out) + "\n")
    print("\n".join(out), flush=True)
    sys.exit(1 if over[names[1]] or different else 0)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError) as error:
        print(f"NO ANSWER: {error}")
        sys.exit(2)

"""Use the benchmark's questions on a reusable on-disk index. Time only ranking."""
import argparse
import json
from pathlib import Path
import re
import statistics
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "bench"))
from bench import SETS, questions

KINDS = ("word", "typing", "words", "misspelled", "title", "phrase")
PROBES = ["ba", "the", "the lord of the rings the return", "batman", "t", "batmen retuns"]


def run(binary, config, job, out):
    config.write_text(json.dumps(job))
    with out.open("w") as log:
        subprocess.run([binary.resolve(), config], stdout=log, check=True)
    with out.open() as results:
        print(json.loads(next(results)), flush=True)
        return [json.loads(row) for row in results]


def sweep(args):
    root = args.scratch.resolve()
    root.mkdir(parents=True, exist_ok=True)
    plan = SETS[args.dataset]
    files = sorted(args.data.resolve().glob(plan["files"]),
                   key=lambda f: int(re.sub(r"\D", "", f.name) or 0))
    if not files:
        raise ValueError("No input files")
    config = root / "job.json"
    job = dict(directory=str(root / "index"), fields=plan["settings"]["searchableAttributes"])
    if args.load:
        inputs = files
        if args.dataset == "movies":
            inputs = [root / "movies.ndjson"]
            with inputs[0].open("w") as out:
                for doc in json.loads(files[0].read_text()):
                    print(json.dumps(doc, ensure_ascii=False), file=out)
        run(args.binaries[0], config, dict(job, files=list(map(str, inputs))), root / "load")
        return
    if not (root / "index" / "manifest").exists():
        raise ValueError("Use --load first")
    cases = questions(plan, list(map(str, files)), args.count)
    kinds = args.kinds.split(",")
    cases["probe"] = [dict(q=q) for q in PROBES]
    groups = [(kind, [q["q"] for q in cases[kind]]) for kind in kinds]
    inputs = [q for _, group in groups for q in group]
    previous = None
    for i, binary in enumerate(args.binaries):
        answers = run(binary, config, dict(job, queries=inputs, rounds=args.rounds), root / f"results-{i}")
        if len(answers) != len(inputs):
            raise ValueError("Wrong answer count")
        offset = 0
        for kind, group in groups:
            medians = []
            for q in group:
                answer = answers[offset]
                if answer["q"] != q:
                    raise ValueError((answer["q"], q))
                medians.append(statistics.median(answer.pop("times")) / 1e6)
                if previous is not None and previous[offset] != answer:
                    raise ValueError(f"Answer changed for {q!r} ({kind})")
                offset += 1
            worst = max(medians)
            print(f"{binary} {kind}  median {statistics.median(medians):.3f} ms  "
                  f"p95 {sorted(medians)[len(medians) * 95 // 100]:.3f} ms  max {worst:.3f} ms  {group[medians.index(worst)]!r}", flush=True)
        previous = answers


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=["movies", "hackernews"])
    parser.add_argument("data", type=Path)
    parser.add_argument("scratch", type=Path)
    parser.add_argument("binaries", nargs="+", type=Path)
    parser.add_argument("--count", type=int, default=5)
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--kinds", default=",".join(KINDS))
    parser.add_argument("--load", action="store_true")
    sweep(parser.parse_args())

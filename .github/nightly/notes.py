"""Writes the notes of a nightly: what a machine knows about it, and what notes.md says."""
import argparse
import os
import re
import subprocess
from datetime import datetime, timezone

REPO = "https://github.com/" + os.environ["GITHUB_REPOSITORY"]
NOTES = ".github/nightly/notes.md"
# No line that names a person's folder, address or key gets into the notes.
PRIVATE = re.compile(r"/(Users|home)/|[A-Z]:\\|\.cache/|\S@\S+\.\w|co-authored-by|generated with|PRIVATE KEY|\b(gh[pousr]|github_pat)_", re.I)


def run(*command):
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout


def part(text, name):
    """The points of a part of notes.md."""
    found = re.search(rf"^## {name}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    return re.findall(r"^- .*", found[1], re.M) if found else []


def told(before):
    """notes.md as it was for the nightly before."""
    mark = re.search(r"<!-- notes of (\w+) -->", run("gh", "release", "view", before, "--json", "body", "--jq", ".body"))
    return run("git", "show", f"{mark[1]}:{NOTES}") if mark else ""


def numbers(before, tag):
    """What each number after `before` changed, the newest first. That's what its tag says."""
    out = run("git", "tag", "--merged", tag, "--no-merged", before, "--sort=-v:refname", "-l", "v*-nightly.*", "--format=%(refname:short) %(contents:subject)")
    # A name behind an @ would be told about it.
    return [re.sub("[<>@]", lambda c: f"&#{ord(c[0])};", line[1:]) for line in out.splitlines() if not PRIVATE.search(line)]


def form(commit):
    """The number of the form in which a version writes its files. The first ones had none."""
    found = re.search(r"^pub const FORMAT: u64 = (\d+)$", run("git", "show", f"{commit}:index/manifest.blood"), re.M)
    return found and found[1]


def main():
    o = argparse.ArgumentParser(description=__doc__)
    o.add_argument("version")
    o.add_argument("commit")
    o.add_argument("--before", default="", help="the tag of the nightly before")
    o = o.parse_args()
    now, then = open(NOTES).read(), told(o.before) if o.before else ""
    made = datetime.fromtimestamp(int(run("git", "show", "-s", "--format=%ct", o.commit)), timezone.utc)
    out = [f"What was on main on {made:%-d %B %Y at %H:%M} UTC, after its tests had passed: commit [{o.commit[:9]}]({REPO}/commit/{o.commit}). **Not for real work yet.** Try it with a copy of your data.", ""]
    if o.before:
        out += [f"## Since {o.before[1:]}", "", *("- **{}** {}".format(*line.split(" ", 1)) for line in numbers(o.before, "v" + o.version)), "",
                f"[Every change]({REPO}/compare/{o.before}...v{o.version})", ""]
    for name in ["What's new", "What got slower"]:
        if points := [p for p in part(now, name) if p not in part(then, name)]:
            out += [f"## {name}", "", *points, ""]
    out += ["## Known faults", "", *part(now, "Known faults"),
            f"- Some answers differ from Meilisearch's, mostly on purpose: [the list]({REPO}/blob/{o.commit}/conformance/not-tested.md#4-where-sic-differs-on-purpose).", ""]
    if o.before:
        out += ["## The files it writes", "", f"The same as {o.before[1:]}: it opens the folder of that one." if form(o.commit) == form(o.before) else
                f"**They have changed since {o.before[1:]}: start it with a new folder, and load your documents again.** It doesn't open the folder of another version, and changes nothing there.", ""]
    file = f"sic-{o.version}"
    out += ["## Which file", "", "| | needs |", "|---|---|",
            f"| `{file}-linux-x86_64.tar.gz` | glibc 2.34 or newer (Ubuntu 22.04, Debian 12, RHEL 9, Amazon Linux 2023) and a processor with AVX2, as nearly all of the last ten years have. On others it ends with `Illegal instruction`. |",
            f"| `{file}-linux-arm64.tar.gz` | the same systems, and Armv8.2 with dot products: Graviton2, Raspberry Pi 5 or newer |",
            f"| `{file}-macos-arm64.tar.gz` | macOS 15 on Apple silicon. It isn't signed: if a browser fetched it, run `xattr -d com.apple.quarantine sic` once |",
            f"| `ghcr.io/{os.environ['GITHUB_REPOSITORY']}:{o.version}` | Docker, on either Linux processor |", "",
            "```sh", f"tar -xzf {file}-linux-x86_64.tar.gz && ./{file}-linux-x86_64/sic --db-path data",
            f"docker run -p 7700:7700 -v sic:/meili_data ghcr.io/{os.environ['GITHUB_REPOSITORY']}:{o.version}", "```", "",
            f"All of them are built with `--lto thin` and a profile, as `sic --version` says: a program that counted its steps loaded and searched made-up documents first, so the compiler knows what runs often. The `.profile.gz` beside each is that profile, with which [the same program can be built again]({REPO}/blob/{o.commit}/CONTRIBUTING.md#versions).", "",
            "The image takes the place of `getmeili/meilisearch`: it has the same folder, user and way to start it, also as `meilisearch --master-key KEY` after its name, and `curl`, `wget` and a shell for health checks. "
            f"`SHA256SUMS` has the sums, and `gh attestation verify FILE --repo {os.environ['GITHUB_REPOSITORY']}` tells whether a file was made here.", ""]
    print("\n".join(out) + f"\n<!-- notes of {run('git', 'rev-parse', 'HEAD').strip()} -->")


if __name__ == "__main__":
    main()

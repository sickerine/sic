"""Deletes old nightlies with their files and images, and what a run that failed left behind. Tags stay."""
import json
import os
import re
import subprocess

REPO = os.environ["GITHUB_REPOSITORY"]
OWNER, NAME = REPO.lower().split("/")
PACKAGE = f"users/{OWNER}/packages/container/{NAME}"
KEEP = 14


def run(*command):
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout


def all_of(path):
    return [one for page in json.loads(run("gh", "api", "--paginate", "--slurp", path)) for one in page]


def delete(path, what):
    print("deletes", what)
    run("gh", "api", "-X", "DELETE", path)


def number(tag):
    """Where a nightly stands among all, None for other tags."""
    found = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)-nightly\.(\d+)", tag)
    return tuple(map(int, found.groups())) if found else None


def stay(releases):
    """The tags of those that stay: the newest, and all that have `kept` in their title."""
    out = sorted((r for r in releases if not r["draft"]), key=lambda r: number(r["tag_name"]), reverse=True)
    return {r["tag_name"] for i, r in enumerate(out) if i < KEEP or "kept" in (r["name"] or "")}


def parts(digest):
    """An image for several processors is a list of others, which have no tag of their own."""
    listed = json.loads(run("skopeo", "inspect", "--raw", f"docker://ghcr.io/{OWNER}/{NAME}@{digest}"))
    return {digest, *(m["digest"] for m in listed.get("manifests", []))}


def all_images():
    try:
        return all_of(f"{PACKAGE}/versions?per_page=100")
    except subprocess.CalledProcessError as failed:
        if "HTTP 404" not in failed.stderr:
            raise SystemExit(failed.stderr)
        return []


def main():
    releases = [r for r in all_of(f"repos/{REPO}/releases?per_page=100") if number(r["tag_name"])]
    staying = stay(releases)
    for r in releases:
        if r["draft"] or r["tag_name"] not in staying:
            delete(f"repos/{REPO}/releases/{r['id']}", f"release {r['tag_name']}{' (a draft)' if r['draft'] else ''}")
    images, used = all_images(), set()
    for i in images:
        if {f"v{tag}" for tag in i["metadata"]["container"]["tags"]} & staying:
            used |= parts(i["name"])
    if images and not used:
        # The last one can't be deleted by itself.
        return delete(PACKAGE, "all images")
    for i in images:
        if i["name"] not in used:
            delete(f"{PACKAGE}/versions/{i['id']}", f"image {i['metadata']['container']['tags'] or i['name']}")


if __name__ == "__main__":
    main()

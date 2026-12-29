"""Tries a program as people get it: loads records, searches, stops, starts again, and opens the folder of an older one."""
import argparse
import random
import subprocess
import tempfile

from ask import Client
from engine import Engine

WORDS = "elephant river mountain library violin harbour lantern orchard compass thunder".split()
COUNT = 5000


def records():
    r = random.Random(7)
    return [{"id": i, "title": " ".join(r.sample(WORDS, r.randint(1, 4))), "year": r.randint(1990, 2019)} for i in range(COUNT)]


def load(c, made):
    c.write("PATCH", "/indexes/books/settings", {"searchableAttributes": ["title"], "filterableAttributes": ["year"], "sortableAttributes": ["year"], "pagination": {"maxTotalHits": COUNT}})
    for first in range(0, COUNT, 1000):
        c.write("POST", "/indexes/books/documents?primaryKey=id", made[first : first + 1000])


def search(c, made):
    """Whether each kind of search finds as many as there are."""
    def ask(**query):
        return c.call("POST", "/indexes/books/search", {"hitsPerPage": 5, **query})

    with_word = [d for d in made if "elephant" in d["title"]]
    some = [d for d in with_word if d["year"] >= 2010]
    either = [d for d in made if ("river" in d["title"] or "violin" in d["title"]) and "harbour" not in d["title"]]
    for what, truth, query in [
        ("a typo", with_word, {"q": "elephnat"}),
        ("a filter", some, {"q": "elephant", "filter": "year >= 2010", "sort": ["year:desc"]}),
        ("a Boolean one", either, {"boolean": "(river OR violin) NOT harbour"}),
    ]:
        got = ask(**query)
        assert got["totalHits"] == len(truth), (what, got["totalHits"], len(truth))
        assert {h["id"] for h in got["hits"]} <= {d["id"] for d in truth} and len(got["hits"]) == 5, (what, got)


class Shipped(Engine):
    def end(self):
        """Told to end as a person or a system does it."""
        self.process.terminate()
        assert self.process.wait(30) == 0, self.log()[-2000:]


def main():
    o = argparse.ArgumentParser(description=__doc__)
    o.add_argument("program")
    o.add_argument("--version", help="what it has to call itself")
    o.add_argument("--commit", help="what it has to be built from")
    o.add_argument("--older", help="a program whose folder it has to open")
    o = o.parse_args()
    made = records()
    says = subprocess.run([o.program, "--version"], capture_output=True, text=True, check=True).stdout
    print(says, end="")
    with tempfile.TemporaryDirectory() as root:
        engine = Shipped(o.program, f"{root}/own")
        c = Client(engine)
        about = c.call("GET", "/version")
        assert about["pkgVersion"] == "1.60.1", about
        assert says.startswith(f"sic {o.version or about['sicVersion']}\n") and says.split()[1] == about["sicVersion"], (says, about)
        assert (o.commit or about["commitSha"]) == about["commitSha"] and f"commit {about['commitSha']}, {about['commitDate']}" in says, (says, about)
        load(c, made)
        search(c, made)
        engine.end()
        engine = Shipped(o.program, f"{root}/own")
        search(Client(engine), made)
        engine.end()
        print(f"loaded {COUNT} records, found the right ones, and again after a new start")
        if not o.older:
            return
        engine = Shipped(o.older, f"{root}/older")
        load(Client(engine), made)
        engine.end()
        engine = Shipped(o.program, f"{root}/older")
        c = Client(engine)
        search(c, made)
        made.append({"id": COUNT, "title": "elephant violin", "year": 2020})
        c.write("POST", "/indexes/books/documents", made[-1:])
        search(c, made)
        engine.end()
        print("opened the folder of the older one")
        try:
            engine = Shipped(o.older, f"{root}/older")
            search(Client(engine), made)
            engine.end()
        except (SystemExit, AssertionError) as refused:
            print(refused)
            print("going back: no")
        else:
            print("going back: yes")


if __name__ == "__main__":
    main()

"""The same random documents in sic and in Meilisearch."""
import json
import subprocess

import documents


def batches(r, count):
    """Later batches replace some of the documents of the earlier ones."""
    all = [[documents.document(r, k) for k in r.sample(range(count), count if i == 0 else count // 5)] for i in range(r.choice([1, 3]))]
    return all if len(all) == 1 else [[documents.without_blanks(d) for d in b] for b in all]


class Both:
    def __init__(self, tool, meilisearch, dir, settings, batches, at_once=False, ours=lambda d: d):
        """`ours` gives the document as sic is to store it."""
        self.tool, self.m, self.dir = tool, meilisearch, dir
        self.m.call("PATCH", "/experimental-features", {f: True for f in ("containsFilter", "foreignKeys", "network", "multimodal")})
        self.m.write("POST", "/indexes", {"uid": "i", "primaryKey": "id"})
        self.change(settings)
        files = []
        for i, b in enumerate(batches):
            files.append(f"{dir}/{i}.ndjson")
            with open(files[-1], "w") as f:
                f.writelines(json.dumps(ours(d)) + "\n" for d in b)
        self.newest = {str(d["id"]): d for b in batches for d in b}
        for b in batches:
            self.m.write("POST", "/indexes/i/documents", json.dumps(b))
        if at_once and len(batches) > 1:
            # How Meilisearch orders values with the same count depends on which came later, so let none be.
            self.m.write("DELETE", "/indexes/i/documents")
            self.m.write("POST", "/indexes/i/documents", json.dumps([self.newest[str(d["id"])] for d in batches[0]]))
        subprocess.run([tool, "load", dir + "/index", dir + "/settings.json", *files], check=True)

    def change(self, settings):
        """Changes settings. Those that need indexing are only for the start."""
        self.m.write("PATCH", "/indexes/i/settings", settings)
        with open(self.dir + "/settings.json", "w") as f:
            json.dump(settings, f)

    def ask(self, questions):
        lines = "\n".join(json.dumps(q) for q in questions).encode()
        answers = subprocess.run([self.tool, "ask", self.dir + "/index", self.dir + "/settings.json"], input=lines, stdout=subprocess.PIPE, check=True).stdout.splitlines()
        assert len(answers) == len(questions)
        return answers

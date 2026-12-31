"""Check that the same questions, judgments and document numbers back the saved rankings."""
import hashlib, json, sys
from retrieval import load


def fingerprint(name):
    rows = load(name)
    digest = hashlib.sha256()
    for key in ("ids", "title", "text", "qid", "query", "judged", "skip"):
        for item in rows[key]:
            digest.update(json.dumps(item, ensure_ascii=False, sort_keys=True).encode() + b"\n")
    return digest.hexdigest()


if __name__ == "__main__":
    for name in sys.argv[1:]:
        print(name, fingerprint(name), flush=True)

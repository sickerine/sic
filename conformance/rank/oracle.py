"""Use a disposable Meilisearch 1.60.2 on loopback. Only modify a fresh index."""
import http.client
import json
import time
import uuid


class Oracle:
    def __init__(self, port):
        self.http = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        self.index = "/indexes/rank_" + uuid.uuid4().hex

    def call(self, method, path, data=None):
        self.http.request(method, path, None if data is None else json.dumps(data),
                          {"Content-Type": "application/json"})
        response = self.http.getresponse()
        value = json.load(response)
        if response.status >= 400:
            raise ValueError(value)
        return value

    def write(self, method, suffix, data=None):
        task = self.call(method, self.index + suffix, data)
        for _ in range(3000):
            item = self.call("GET", "/tasks/" + str(task["taskUid"]))
            if item["status"] == "succeeded":
                return
            if item["status"] in ("failed", "canceled"):
                raise ValueError(item)
            time.sleep(.01)
        raise TimeoutError(task)

    def __enter__(self):
        assert self.call("GET", "/version")["pkgVersion"] == "1.60.2"
        self.write("PATCH", "/settings", {"searchableAttributes": ["title", "body"]})
        return self

    def __exit__(self, *args):
        self.write("DELETE", "")
        self.http.close()

    def search(self, q, **params):
        return self.call("POST", self.index + "/search", dict(
            q=q, showRankingScore=True, showRankingScoreDetails=True, **params))

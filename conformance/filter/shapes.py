"""Compares `_geojson` with Meilisearch: what's said about malformed values, and which documents areas find.

    python3 conformance/filter/shapes.py FILTER_TOOL MEILISEARCH [ROUNDS] [DOCUMENTS] [FILTERS] [SEED]

Where the two differ, shapely (`pip install shapely`) says who's right about each document: Meilisearch finds some
that are elsewhere, see README.md. Shapes on the whole globe, where it isn't used to the 180th meridian, are counted
by themselves.
"""
import json
import math
import random
import subprocess
import sys
import tempfile

import shapely
from shapely.geometry import LineString, MultiPoint, Point, Polygon

from reference import Reference


def main():
    tool, binary = sys.argv[1:3]
    rounds, count, filters, seed = [int(x) for x in sys.argv[3:]] + [4, 1000, 300, 1][len(sys.argv) - 3:]
    wrong = malformed(tool, binary, random.Random(seed), 300)
    for world in (False, True):
        checked = refused = found = differ = mistakes = unknown = 0
        for n in range(rounds):
            r = random.Random(seed * 1000 + n)
            with tempfile.TemporaryDirectory() as dir, Reference(binary) as m:
                docs = [document(r, k, world) for k in range(count)]
                settings = {"filterableAttributes": [["_geojson"], ["_geo", "_geojson"], ["_geo"], ["*"]][n % 4]}
                write(dir, "settings.json", settings)
                with open(dir + "/docs", "w") as f:
                    f.writelines(json.dumps(d) + "\n" for d in docs)
                subprocess.run([tool, "load", dir + "/index", dir + "/settings.json", dir + "/docs"], check=True)
                m.write("POST", "/indexes", {"uid": "i", "primaryKey": "id"})
                m.write("PATCH", "/indexes/i/settings", settings)
                m.write("POST", "/indexes/i/documents", json.dumps(docs))
                questions = [{"filter": some_filter(r, world)} for _ in range(filters)]
                answers = subprocess.run([tool, "ask", dir + "/index", dir + "/settings.json"], input="\n".join(map(json.dumps, questions)).encode(), stdout=subprocess.PIPE, check=True).stdout.splitlines()
                for q, a in zip(questions, answers):
                    ours = json.loads(a)
                    status, theirs = m.call("POST", "/indexes/i/documents/fetch", {"fields": ["id"], "limit": 1000000, **q})
                    checked += 1
                    if status != 200:
                        refused += 1
                        if ours.get("message") != theirs["message"].replace("Index `i`: ", "", 1):
                            differ += 1
                            print(q, "\n  ours  ", json.dumps(ours)[:300], "\n  theirs", json.dumps(theirs)[:300])
                        continue
                    a, b = set(ours.get("keys", [])), {str(d["id"]) for d in theirs["results"]}
                    found += b != set()
                    if a != b:
                        differ += 1
                        area, drawn = area_of(q["filter"]), {}
                        for k in sorted(a ^ b):
                            truth = is_in(docs[int(k)], area, drawn, 5000 if world else 1000, "_geo" in settings["filterableAttributes"])
                            unknown += truth is None
                            if truth is not None and (truth != q["filter"].startswith("NOT")) != (k in a):
                                mistakes += 1
                                if mistakes <= 4:
                                    print("round", n, q, "only ours" if k in a else "only theirs", json.dumps(docs[int(k)])[:900])
        print(f"{'the whole globe' if world else 'away from its edges'}: {checked} filters, {refused} refused, {found} find something, {differ} differ, in which sic is wrong about {mistakes} documents and {unknown} aren't decided")
        wrong += mistakes
    sys.exit(wrong > 0)


def way(a, b, step):
    """Places on the shortest way from one place to another."""
    (x1, y1), (x2, y2) = a, b
    p, q, r, s = map(math.radians, (x1, y1, x2, y2))
    d = 2 * math.asin(min(1, math.sqrt(math.sin((s - q) / 2) ** 2 + math.cos(q) * math.cos(s) * math.sin((r - p) / 2) ** 2)))
    n = math.ceil(d * 6371008.8 / step)
    out = [(x1, y1)]
    for i in range(1, n):
        f = i / n
        g, h = math.sin((1 - f) * d) / math.sin(d), math.sin(f * d) / math.sin(d)
        x = g * math.cos(q) * math.cos(p) + h * math.cos(s) * math.cos(r)
        y = g * math.cos(q) * math.sin(p) + h * math.cos(s) * math.sin(r)
        z = g * math.sin(q) + h * math.sin(s)
        out.append((math.degrees(math.atan2(y, x)), math.degrees(math.atan2(z, math.hypot(x, y)))))
    return out


def dense(places, step):
    return [p for a, b in zip(places, places[1:]) for p in way(a, b, step)] + [tuple(places[-1])]


def area_of(text):
    """What a filter asks for, as polygons and for places by itself."""
    name, inside = text.removeprefix("NOT ").split("(", 1)
    n = [float(x) for x in inside.replace("[", "").replace("]", "").rstrip(")").split(",")]
    if name == "_geoRadius":
        lat, lng, far = math.radians(n[0]), math.radians(n[1]), n[2] / 6371008.8
        ring = []
        for i in range(int(n[3]) if len(n) > 3 else 125):
            a = 2 * math.pi * i / (int(n[3]) if len(n) > 3 else 125)
            y = math.asin(math.sin(lat) * math.cos(far) + math.cos(lat) * math.sin(far) * math.cos(a))
            x = lng + math.atan2(math.sin(a) * math.sin(far) * math.cos(lat), math.cos(far) - math.sin(lat) * math.sin(y))
            ring.append(((math.degrees(x) + 540) % 360 - 180, math.degrees(y)))

        def near(x, y):
            d = math.sin((math.radians(y) - lat) / 2) ** 2 + math.cos(lat) * math.cos(math.radians(y)) * math.sin((math.radians(x) - lng) / 2) ** 2
            return 2 * 6371000 * math.asin(math.sqrt(d)) <= n[2]
    elif name == "_geoBoundingBox":
        ring = [(n[1], n[0]), (n[3], n[0]), (n[3], n[2]), (n[1], n[2])]

        wide = (n[1] - n[3]) % 360 or 360 * (n[1] > n[3])
        if wide >= 180:
            # The shortest ways would go around the other side, so it's two halves here that follow the parallels.
            west = [n[3] + wide * i / 20000 for i in range(20001)]
            halves = [[(x, n[0]) for x in half] + [(x, n[2]) for x in half[::-1]] for half in (west[:10001], west[10000:])]
            ring = None

        def near(x, y):
            return n[2] <= y <= n[0] and (n[3] <= x <= n[1] if n[3] <= n[1] else x >= n[3] or x <= n[1])
    else:
        ring, near = list(zip(n[1::2], n[::2])), lambda x, y: False
    return [r + r[:1] for r in ([ring] if ring else halves)], near


def is_in(doc, area, drawn, step, places):
    """None if it can't be said on a flat map, be it one with the 180th meridian at its sides or in the middle. `drawn` keeps the area for the next document."""
    if places and doc.get("_geo") and area[1](doc["_geo"]["lng"], doc["_geo"]["lat"]):
        return True
    shapes = list(parts(doc.get("_geojson")))
    make = {"p": MultiPoint, "l": LineString, "r": lambda p: shapely.make_valid(Polygon(p))}
    answers = []
    for i, part in enumerate(area[0]):
        for kind, own in shapes:
            answers.append(None)
            for middle in (0, 180):
                if (i, middle) not in drawn:
                    a = flat(part, middle, step)
                    drawn[i, middle] = a and shapely.make_valid(Polygon(a))
                b = flat(own, middle, 10000)
                if drawn[i, middle] and b:
                    answers[-1] = drawn[i, middle].intersects(make[kind](b))
                    break
    return True if True in answers else None if None in answers else False


def flat(places, middle, step):
    out = [((x - middle + 540) % 360 - 180, y) for x, y in places]
    if step == 10000 and len(places) == 1:
        return out
    out = dense(out, step)
    return None if any(abs(a[0] - b[0]) > 180 for a, b in zip(out, out[1:])) or max(abs(p[0]) for p in out) > 179 else out


def parts(g):
    kind = g and g["type"]
    if kind in ("Feature", "FeatureCollection", "GeometryCollection"):
        for x in [g["geometry"]] if kind == "Feature" else g["features"] if kind == "FeatureCollection" else g["geometries"]:
            yield from parts(x)
    elif kind:
        c = g["coordinates"]
        yield from {"Point": lambda: [("p", [c])], "MultiPoint": lambda: [("p", [x]) for x in c], "LineString": lambda: [("l", c)], "MultiLineString": lambda: [("l", x) for x in c],
                    "Polygon": lambda: [("r", c[0])], "MultiPolygon": lambda: [("r", x[0]) for x in c]}[kind]()


def write(dir, name, value):
    with open(f"{dir}/{name}", "w") as f:
        f.write(json.dumps(value) + "\n")
    return f"{dir}/{name}"


def malformed(tool, binary, r, count):
    """Every document is a batch of its own. Gives how many outcomes differ."""
    with tempfile.TemporaryDirectory() as dir, Reference(binary) as m:
        docs = []
        for k in range(count):
            d = {"id": k, "_geojson": broken(r, document(r, k, False).get("_geojson"))}
            docs.append(d)
        settings = {"filterableAttributes": ["_geojson"]}
        files = [write(dir, str(k), d) for k, d in enumerate(docs)]
        said = subprocess.run([tool, "load", dir + "/index", write(dir, "settings.json", settings), *files], stdout=subprocess.PIPE, check=True).stdout.splitlines()
        ours = {x["file"]: x for x in map(json.loads, said)}
        m.write("POST", "/indexes", {"uid": "i", "primaryKey": "id"})
        m.write("PATCH", "/indexes/i/settings", settings)
        wrong = refused = 0
        for k, d in enumerate(docs):
            task = m.call("POST", "/indexes/i/documents", json.dumps([d]))[1]
            while task.get("status") not in ("succeeded", "failed"):
                task = m.call("GET", f"/tasks/{task.get('taskUid', task.get('uid'))}")[1]
            a, b = ours.get(k), task["error"]
            refused += b is not None
            same = a is None and b is None or a is not None and b is not None and (a["code"], a["message"]) == (b["code"], b["message"].replace("Index `i`: ", "", 1))
            # Meilisearch takes a polygon without any ring and then fails in the middle of indexing. Here it's just an empty shape.
            same = same or a is None and b["code"] == "internal" and "invalid ring" in b["message"]
            if not same:
                wrong += 1
                if wrong <= 6:
                    print(json.dumps(d)[:300], "\n  ours  ", a and a["message"][:300], a and a["code"], "\n  theirs", b and b["message"][:300], b and b["code"])
        print(f"{count} documents with odd shapes, {refused} refused, {wrong} differ")
        return wrong


def broken(r, shape):
    """The same with something about it changed, or something else."""
    if shape is None or r.random() < .1:
        return r.choice([None, 1, "Point", [], {}, {"type": "Point"}, {"type": None}, {"type": 5, "coordinates": [1, 2]}, {"type": "Circle", "coordinates": [1, 2]}, {"coordinates": [1, 2]}, True])
    shape = json.loads(json.dumps(shape))
    places = []

    def walk(v):
        if isinstance(v, (dict, list)):
            places.append(v)
            for x in v.values() if isinstance(v, dict) else v:
                walk(x)
    walk(shape)
    for _ in range(r.choice([0, 1, 1, 2])):
        v = r.choice(places)
        odd = r.choice([None, 1, "a", [], {}, [1], [1, 2, 3], [[1, 2]], True, -7.5, {"type": "Point", "coordinates": [1, 2]}])
        if isinstance(v, list):
            if v and r.random() < .5:
                v[r.randrange(len(v))] = odd
            elif v:
                v.pop()
            else:
                v.append(odd)
        else:
            k = r.choice(list(v) + ["bbox", "id", "properties", "extra"]) if v else "type"
            if r.random() < .3 and k in v:
                del v[k]
            else:
                v[k] = odd
    return shape


def near(r, world):
    if world:
        return r.choice([(r.uniform(-180, 180), r.uniform(-85, 85)), (180 * r.choice([-1, 1]), r.uniform(-60, 60)), (r.uniform(-180, 180), 88 * r.choice([-1, 1]))])
    return r.choice([(r.uniform(-120, 120), r.uniform(-55, 55)), (r.gauss(4, 3), r.gauss(47, 3))])


def ring(r, lng, lat, size, n):
    """Places around another, in order."""
    out = []
    for i in range(n):
        a, d = (i + r.random() * .9) / n * 2 * math.pi, size * r.uniform(.3, 1)
        x, y = lng + d * math.cos(a) / max(.2, math.cos(math.radians(lat))), max(-89.5, min(89.5, lat + d * math.sin(a)))
        out.append([round((x + 540) % 360 - 180, r.choice([3, 6, 12])), round(y, r.choice([3, 6, 12]))])
    return out


def geometry(r, world, depth=0):
    lng, lat = near(r, world)
    size = r.choice([.001, .1, 1, 5, 15])
    kind = r.choice(["Point", "Point", "MultiPoint", "LineString", "MultiLineString", "Polygon", "Polygon", "MultiPolygon", "GeometryCollection"])

    def closed(size, n):
        p = ring(r, lng, lat, size, n)
        return p + [p[0]]
    if kind == "GeometryCollection":
        return {"type": kind, "geometries": [geometry(r, world, depth + 1) for _ in range(r.randrange(3 if depth < 2 else 1))]}
    coordinates = {"Point": lambda: ring(r, lng, lat, size, 1)[0], "MultiPoint": lambda: ring(r, lng, lat, size, r.randint(1, 5)),
                   "LineString": lambda: ring(r, lng, lat, size, r.randint(2, 6)), "MultiLineString": lambda: [ring(r, *near(r, world), size, r.randint(2, 4)) for _ in range(r.randint(1, 3))],
                   "Polygon": lambda: [closed(size, r.randint(3, 9))] + ([closed(size * .2, 4)] if r.random() < .2 else []),
                   "MultiPolygon": lambda: [[closed(size, r.randint(3, 6))] for _ in range(r.randint(1, 2))]}[kind]()
    return {"type": kind, "coordinates": coordinates}


def document(r, key, world):
    d = {"id": key}
    if r.random() < .3:
        lng, lat = near(r, world)
        d["_geo"] = {"lat": lat, "lng": max(-180, min(180, lng))}
    if r.random() < .9:
        g = geometry(r, world)
        k = r.random()
        if k < .1:
            g = {"type": "Feature", "geometry": g, "properties": r.choice([None, {"a": 1}])}
        elif k < .2:
            g = {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": x, "properties": {}} for x in (g, geometry(r, world))]}
        d["_geojson"] = g
    return d


def some_filter(r, world):
    lng, lat = near(r, world)
    lng = max(-180, min(180, lng))
    size = r.choice([.01, 1, 4, 10, 25] + ([60, 100] if world else []))
    k = r.random()
    if k < .4:
        points = ring(r, lng, lat, size, r.randint(3, 8))
        if r.random() < .05:
            points[r.randrange(len(points))] = [r.choice([181, "a", 3]), r.choice([91, 3, "inf"])]
        f = "_geoPolygon(" + ", ".join(f"[{y}, {x}]" for x, y in points) + ")"
    elif k < .7:
        extra = r.choice(["", "", f", {r.choice([3, 4, 10, 50, 1000, 2, 1001])}"])
        f = f"_geoRadius({lat:.6f}, {lng:.6f}, {size * 60000:.1f}{extra})"
    else:
        # North-east and south-west corners.
        f = f"_geoBoundingBox([{min(90, lat + size):.6f}, {(lng + size * 1.3 + 540) % 360 - 180:.6f}], [{max(-90, lat - size):.6f}, {(lng - size + 540) % 360 - 180:.6f}])"
    return r.choice([f, f, f, f"NOT {f}"])


main()

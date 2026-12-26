#!/usr/bin/env python3
"""Measures Qdrant on the vectors, filters and right answers that conformance/vector/scale.py prepares.

    vectors.py FOLDER DIMENSIONS PLAN STEP [--work DIR]

PLAN is `plain` (floats and their graph, all settings as they come) or `small` (one byte per number in memory with the
graph, floats on disk to score the best again, as its guide on memory recommends). STEP is `load`, `warm`, `cold` or `clean`.
Needs numpy and qdrant-client.
"""
import argparse, json, os, shutil, signal, subprocess, time
import numpy as np
from qdrant_client import QdrantClient, models as m
import machine

p = argparse.ArgumentParser()
p.add_argument("folder"), p.add_argument("dimensions", type=int), p.add_argument("plan", choices=["plain", "small"])
p.add_argument("step", choices=["load", "warm", "cold", "clean"]), p.add_argument("--work", default=os.path.expanduser("~/.cache/sic/work/engines"))
a = p.parse_args()
home, program = f"{a.work}/run/qdrant-{a.plan}", f"{a.work}/app/qdrant/qdrant"
path = f"{a.work}/results/qdrant-{a.plan}.json"
if a.step == "clean":
    shutil.rmtree(home, ignore_errors=True)
    raise SystemExit
os.makedirs(home, exist_ok=True)
result = json.load(open(path)) if os.path.exists(path) else {}
data = np.memmap(a.folder + "/data", "<f4", "r").reshape(-1, a.dimensions)
asked = np.fromfile(a.folder + "/queries", "<f4").reshape(-1, a.dimensions)
masks = sorted(f for f in os.listdir(a.folder) if f.startswith(("random", "topic")))

if a.step == "cold":
    machine.evict(machine.files(home))
began = time.perf_counter()
process = subprocess.Popen([program, "--disable-telemetry"], cwd=home, stdout=open(home + "/log", "a"), stderr=subprocess.STDOUT, env={
    **os.environ, "QDRANT__SERVICE__HTTP_PORT": "7908", "QDRANT__SERVICE__GRPC_PORT": "7958", "QDRANT__SERVICE__HOST": "127.0.0.1", "QDRANT__CLUSTER__ENABLED": "false"})
watch = machine.Watch(process.pid)
client = QdrantClient(host="127.0.0.1", port=7908, grpc_port=7958, prefer_grpc=True, timeout=600, check_compatibility=False)
try:
    while True:
        try:
            client.get_collections()
            if a.step == "load" or client.get_collection("docs").status == m.CollectionStatus.GREEN:
                break
        except Exception:
            if process.poll() is not None:
                raise
        time.sleep(0.02)
    ready = time.perf_counter() - began
    if a.step == "load":
        small = a.plan == "small"
        client.create_collection("docs", vectors_config=m.VectorParams(size=a.dimensions, distance=m.Distance.COSINE, on_disk=small),
            quantization_config=m.ScalarQuantization(scalar=m.ScalarQuantizationConfig(type=m.ScalarType.INT8, quantile=0.99, always_ram=True)) if small else None,
            optimizers_config=m.OptimizersConfigDiff(max_segment_size=5_000_000, default_segment_number=1), shard_number=1)
        for name in masks:
            client.create_payload_index("docs", name, m.PayloadSchemaType.BOOL)
        flags = {name: np.fromfile(f"{a.folder}/{name}", "u1") for name in masks}
        began = time.perf_counter()
        for start in range(0, len(data), 1000):
            ids = range(start, min(len(data), start + 1000))
            client.upsert("docs", m.Batch(ids=list(ids), vectors=data[start:start + 1000].tolist(), payloads=[{n: True for n in masks if flags[n][i]} for i in ids]), wait=False)
        result["received"] = time.perf_counter() - began
        while client.get_collection("docs").status != m.CollectionStatus.GREEN or client.get_collection("docs").points_count < len(data):
            time.sleep(0.5)
        time.sleep(3)
        while client.get_collection("docs").status != m.CollectionStatus.GREEN:
            time.sleep(0.5)
        info = client.get_collection("docs")
        result |= {"settled": time.perf_counter() - began, "indexed": info.indexed_vectors_count, "segments": info.segments_count}
        sizes = {}
        for f, s in machine.sizes(machine.files(home + "/storage")).items():
            kind = "/".join(f.split("/segments/")[-1].split("/")[1:3]) if "/segments/" in f else f.split("/")[-2]
            sizes[kind] = sizes.get(kind, 0) + s
        result |= {"disk": sum(sizes.values()), "files": sizes}
        result["load"] = watch.result()
    else:
        out = result[a.step] = {"start": ready}
        with np.load(a.folder + "/truth.npz") as f:
            truth = {k: f[k] for k in f}
        for name in ["all"] + (masks if a.step == "warm" else ["random10", "topic10"]):
            for ef in (32, 64, 128, 256) if a.step == "warm" else (128,):
                only = None if name == "all" else m.Filter(must=[m.FieldCondition(key=name, match=m.MatchValue(value=True))])
                ask = lambda v: [h.id for h in client.query_points("docs", query=v, query_filter=only, limit=10, search_params=m.SearchParams(hnsw_ef=ef), with_payload=False).points]
                vectors = [v.tolist() for v in asked]
                if a.step == "warm":
                    [ask(v) for v in vectors]
                times, reads, found = [], [], []
                for v in vectors if a.step == "warm" else vectors[:15]:
                    if a.step == "cold":
                        machine.evict(machine.files(home))
                    before, began = watch.read(), time.perf_counter()
                    found.append(ask(v))
                    times.append((time.perf_counter() - began) * 1000), reads.append(watch.read() - before)
                right = sum(len(set(x) & set(map(int, y))) for x, y in zip(found, truth[name])) / (10 * len(found))
                out[f"{name} {ef}"] = {"recall": right, "p50": float(np.median(times)), "p95": float(np.percentile(times, 95)), "read": float(np.median(reads))}
                print(name, ef, out[f"{name} {ef}"], flush=True)
        out |= watch.result()
finally:
    watch.over = True
    process.send_signal(signal.SIGTERM)
    process.wait()
os.makedirs(a.work + "/results", exist_ok=True)
json.dump(result, open(path, "w"), indent=1)

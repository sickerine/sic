"""Compare readers of fixed public prefixes. Report per-question nDCG and projection work."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

import numpy as np
import torch
import torch.nn.functional as F
from safetensors.torch import load_file
from transformers import AutoModel, AutoModelForSequenceClassification, AutoTokenizer
import retrieval as r
import judged
from score import each
from check_prefixes import baseline_scores

sources = json.load(open('bench/readers.json'))
torch.set_num_threads(4)
torch.set_num_interop_threads(1)


def fetch(key):
    repo, revision, files = sources[key]
    root = Path(key)
    for name, expected in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            url = f'https://huggingface.co/{repo}/resolve/{revision}/{name}'
            subprocess.run(['curl', '-fsSL', '--retry', '4', '--retry-all-errors', '--max-time', '150', url, '-o', str(target)], check=True)
        raw = target.read_bytes()
        if len(expected) == 40:
            digest = hashlib.sha1(b'blob %d\0' % len(raw) + raw).hexdigest()
        else:
            digest = hashlib.sha256(raw).hexdigest()
        assert digest == expected, (name, digest, expected)
    return root


def model(key):
    root = fetch(key)
    tokenizer = AutoTokenizer.from_pretrained(root, local_files_only=True)
    if key == 'ettin':
        encoder = AutoModel.from_pretrained(root, local_files_only=True).float().eval()
        a, b, c = [load_file(root / part / 'model.safetensors') for part in ('2_Dense', '3_LayerNorm', '4_Dense')]

        def score(batch):
            vec = encoder(**batch).last_hidden_state[:, 0]
            x = F.gelu(F.linear(vec, a['linear.weight']))
            x = F.layer_norm(x, (256,), b['norm.weight'], b['norm.bias'])
            return F.linear(x, c['linear.weight'], c['linear.bias']).flatten()
    else:
        encoder = AutoModelForSequenceClassification.from_pretrained(root, local_files_only=True).float().eval()

        def score(batch):
            return encoder(**batch).logits.flatten()
    print(key, type(encoder).__name__, sum(v.numel() for v in encoder.parameters()))
    return tokenizer, score


@torch.inference_mode()
def read(key, tok, score, questions, documents):
    limit = 256
    classic = key in ('tiny', 'L6')
    tokens = tok(questions, documents, padding=False, truncation='longest_first', max_length=limit,
                 return_token_type_ids=classic, return_attention_mask=True)
    lens = np.array(list(map(len, tokens['input_ids'])))
    assert lens.max() <= limit
    if classic:
        assert all(t[0] == 0 and t[-1] == 1 for t in tokens['token_type_ids'])
    order = np.argsort(lens, kind='stable')
    pred = np.zeros(len(lens))
    for off in range(0, len(order), 16):
        idx = order[off:off + 16]
        width = int(lens[idx].max())
        batch = {}
        for k in ['input_ids', 'attention_mask'] + (['token_type_ids'] if classic else []):
            pad = tok.pad_token_id if k == 'input_ids' else 0
            batch[k] = torch.tensor([tokens[k][i] + [pad] * (width - lens[i]) for i in idx], dtype=torch.long)
        values = score(batch).numpy()
        assert values.shape == (len(idx),) and np.isfinite(values).all()
        pred[idx] = values
        if off % 2000 == 0:
            print(key, limit, off, len(order))
    return pred, lens


def inputs(name):
    if name == 'us':
        subprocess.run(['sha256sum', '-c', 'bench/prefixes/shop.sha256'], check=True)
        rows = json.load(open('found/us.json'))
        grades = {'E': 1, 'S': .1, 'C': .01, 'I': 0}
        gold = [{int(k): grades[v] for k, v in labels.items()} for _, _, labels, _ in rows]
        docs = [' '.join(row[k] for k in ['title', 'brand', 'color', 'points']).strip()
                for row in map(json.loads, open('shop.ndjson'))]
        return [q for _, q, _, _ in rows], docs, gold, [None] * len(rows)
    root = fetch(name)

    def records(kind):
        if name == 'litsearch':
            import pyarrow.parquet as pq
            for batch in pq.ParquetFile(root / kind / 'test-00000-of-00001.parquet').iter_batches(batch_size=2048):
                yield from batch.to_pylist()
        else:
            with (root / ('qrels/test.jsonl' if kind == 'qrels' else kind + '.jsonl')).open() as stream:
                for line in stream:
                    row = json.loads(line)
                    if 'score' in row:
                        row['score'] = float(row['score'])
                    yield row

    r.sets.download = lambda _: (records('corpus'), records('queries'), records('qrels'))
    data = r.load(name)
    assert name + ' ' + judged.fingerprint(name) in Path('bench/judged.sha256').read_text().splitlines()
    return data['query'], r.sets.texts(data), data['judged'], data['skip']


def encode(lines):
    def batch(chunk):
        raw = ''.join(x.replace('\\', '\\\\').replace('\n', '\\n').replace('\r', '\\r') + '\n' for x in chunk)
        out = subprocess.check_output(['./pieces', 'encoder', 'english.model'], input=raw.encode())
        v = np.frombuffer(out, '<f4').reshape(len(chunk), 384)
        length = np.sqrt(np.cumsum(v * v, axis=1)[:, -1:])
        return v / np.where(length > 0, length, 1)

    with ThreadPoolExecutor(4) as pool:
        return np.concatenate(list(pool.map(batch, [lines[i:i + 256] for i in range(0, len(lines), 256)])))


def ladder(queries, docs, rows, ids):
    query = encode(['Represent this sentence for searching relevant passages: ' + queries[i] for i in ids])
    where = {i: j for j, i in enumerate(ids)}

    def vectors(items, limit):
        unique = sorted({d for group in items for d in group if docs[d]})
        if not unique:
            return {}
        v = encode([docs[d].encode()[:limit].decode(errors='ignore') for d in unique])
        return dict(zip(unique, v))

    def rank(i, pool, vectors, initial, ratio):
        valid = [d for d in pool if d in vectors]
        sims = [float(np.cumsum(query[where[i]] * vectors[d])[-1]) for d in valid]
        it = iter([valid[j] for j in np.argsort(-np.array(sims), kind='stable')])
        meaning = [next(it) if d in vectors else d for d in pool]
        return sorted(pool, key=lambda d: (-(ratio / (61 + meaning.index(d)) +
                                              (1 - ratio) / (61 + initial.index(d))), initial.index(d)))

    short = vectors(rows.values(), 200)
    print('glance', len(short))
    best = {k: rank(k[0], row, short, row, .5)[:20] for k, row in rows.items()}
    long = vectors(best.values(), 800)
    print('long', len(long))
    return {k: rank(k[0], group, long, rows[k], float(np.float32(.9)))
            if any(len(docs[d].encode()) > 200 for d in group) else group for k, group in best.items()}


def run(name, part, total, *, sample=None):
    queries, docs, gold, skip = inputs(name)
    prefixes = np.load('bench/prefixes/' + name + '.npz')
    modes = ['six'] if name == 'us' else ['six', 'mixed']
    assert len(queries) == len(prefixes['six']) == len(gold)
    ids = np.array_split(np.arange(len(queries)), total)[part]
    saved = {k: prefixes[k] for k in modes}
    rows = {}
    pairs = {}
    scores = {}
    for mode in modes:
        base = saved[mode]
        baseline, rival = baseline_scores(name, mode, prefixes, gold)
        for i in ids:
            ds = [int(d) for d in base[i] if d >= 0]
            assert len(set(ds)) == len(ds) and skip[i] not in ds and all(d < len(docs) for d in ds)
            scores[i, mode] = dict(base=baseline[i], es=rival[i])
            for depth in [20, 50]:
                rows[i, mode, depth] = ds[:depth]
            for d in ds:
                pairs.setdefault((i, d), len(pairs))

    # Keep the extra pairs in separate batches so the original inputs keep their padding.
    original = len(pairs)
    extra = Path('bench/prefixes/more') / (name + '.npz')
    if name != 'us':
        more = np.load(extra)['ids']
        assert len(more) == len(queries)
        for i in ids:
            for d in more[i]:
                if d >= 0:
                    assert d != skip[i] and d < len(docs)
                    assert (i, int(d)) not in pairs
                    pairs[i, int(d)] = len(pairs)
    print(name, part, 'pairs', original, 'extra', len(pairs) - original, flush=True)
    if sample is not None:
        pairs = dict(list(pairs.items())[:sample])
        original = min(sample, original)
        ids = sorted({i for i, d in pairs})
        scores = {k: v for k, v in scores.items() if k[0] in ids}
        rows = {k: [d for d in ds if (k[0], d) in pairs] for k, ds in rows.items() if k[0] in ids}
    raw = {}

    def ndcg(i, ds):
        return each([ds], [gold[i]])[0, 0]

    print('questions', len(ids), 'distinct pairs', len(pairs))
    which = list(pairs)
    for key in ['tiny', 'L6', 'ettin']:
        tok, score = model(key)
        pred, lengths = np.empty(len(pairs)), np.empty(len(pairs), dtype=int)
        started = time.process_time()
        bounds = list(range(0, original, 2048)) + list(range(original, len(pairs), 2048)) + [len(pairs)]
        for j, end in zip(bounds, bounds[1:]):
            batch = which[j:end]
            pred[j:j + len(batch)], lengths[j:j + len(batch)] = read(
                key, tok, score, [queries[i] for i, d in batch], [docs[d] for i, d in batch])
            print(key, j + len(batch), len(pairs), time.process_time())
        raw[key], raw[key + '_tokens'] = pred.astype('f4'), lengths.astype('i2')
        per_pair = (time.process_time() - started) * 1000 / max(1, len(pairs))
        for (i, mode, depth), ds in rows.items():
            pos = [pairs[i, d] for d in ds]
            order = np.argsort(-pred[pos], kind='stable')
            mixed = np.argsort(-(1 / (61 + np.argsort(order)) + 1 / (61 + np.arange(len(pos)))), kind='stable')
            result = scores[i, mode]
            tag = key + str(depth)
            result[tag] = ndcg(i, [ds[j] for j in mixed])
            t = lengths[pos]
            if key == 'ettin':
                w = np.minimum(64, t - 1)
                local = (2 * w + 1) * t - w * (w + 1)
                mac = 7 * 8.5 * 256**2 * t + 512 * (3 * t**2 + 4 * local)
            else:
                n, d = (2, 128) if key == 'tiny' else (6, 384)
                mac = n * (12 * t * d**2 + 2 * t**2 * d)
            result['g' + tag] = float(mac.sum() / 1e9)
            result['cpu' + tag] = per_pair * len(ds)
        del tok, score
    if not Path('english.model').exists():
        fetch('english')
        subprocess.run(['./pieces', 'round', 'english', 'english.model', '512'], check=True)
    for (i, mode, depth), ds in ladder(queries, docs, rows, ids).items():
        scores[i, mode]['english' + str(depth)] = ndcg(i, ds)
    path = Path('points')
    path.mkdir(exist_ok=True)
    np.savez_compressed(path / f'scores-{name}-{part}.npz', question=np.array([i for i, d in which], 'i4'),
                        document=np.array([d for i, d in which], 'i4'), **raw)
    out = [[name, int(i), mode, vals] for (i, mode), vals in scores.items()]
    (path / f'{name}-{part}.json').write_text(json.dumps(out, allow_nan=False))
    return which


if __name__ == '__main__':
    run(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]))

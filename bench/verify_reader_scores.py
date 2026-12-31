"""Reject incomplete or duplicated per-pair scores before releasing the combined artifact."""
import json
from pathlib import Path
import numpy as np

parts = json.load(open('bench/reader_parts.json'))
output = Path('points')
files = set()
pairs = 0
for name, count in parts.items():
    with np.load(f'bench/prefixes/{name}.npz') as saved:
        orders = [saved['six']]
        if name != 'us':
            orders.append(saved['mixed'])
            with np.load(f'bench/prefixes/more/{name}.npz') as extra:
                orders.append(extra['ids'])
    for part, ids in enumerate(np.array_split(np.arange(len(orders[0])), count)):
        expected = dict.fromkeys((i, d) for order in orders for i in ids for d in order[i] if d >= 0)
        stem = f'{name}-{part}'
        path = output / f'scores-{stem}.npz'
        files.add(path)
        with np.load(path) as z:
            assert list(zip(z['question'], z['document'], strict=True)) == list(expected), stem
            for key in ('tiny', 'L6', 'ettin'):
                scores, lengths = z[key], z[key + '_tokens']
                assert scores.shape == lengths.shape == (len(expected),), (stem, key)
                assert np.isfinite(scores).all() and np.all((lengths > 0) & (lengths <= 256)), (stem, key)
        pairs += len(expected)
assert files == set(output.glob('*.npz'))
print('Verified', len(files), 'score files covering', pairs, 'distinct question-document pairs.')

"""Measure the first twenty pairs of each partition, reusing downloads on one CPU runner."""
import functools
import json
from pathlib import Path
import time
import numpy as np
import readers as r

keys = ('tiny', 'L6', 'ettin')
clock = lambda: time.clock_gettime(time.CLOCK_MONOTONIC_RAW)
r.inputs = functools.lru_cache(maxsize=1)(r.inputs)
r.model = functools.cache(r.model)
times = {}


def timed(fn):
    @functools.wraps(fn)
    def measure(*args, **kwargs):
        start = clock()
        result = fn(*args, **kwargs)
        times[args[0] if fn.__name__ == 'read' else 'english'] = clock() - start
        return result
    return measure


r.read = timed(r.read)
r.ladder = timed(r.ladder)
print('thousands of instructions')
for name, count in json.load(open('bench/reader_parts.json')).items():
    for part in range(count):
        times.clear()
        which = r.run(name, part, count, sample=20)
        stem = f'{name}-{part}'
        assert len(which) == 20
        with np.load(f'points/scores-{stem}.npz') as z:
            assert list(zip(z['question'], z['document'])) == which
            for key in keys:
                assert z[key].shape == z[key + '_tokens'].shape == (20,)
                assert np.isfinite(z[key]).all() and np.all((z[key + '_tokens'] > 0) & (z[key + '_tokens'] <= 256))
        rows = json.loads(Path(f'points/{stem}.json').read_text())
        assert rows and all('english50' in a[-1] for a in rows)
        assert set(times) == set(keys) | {'english'}
        print('verified', stem, '20 pairs, wall s/1000', *(round(50 * times[k], 2) for k in (*keys, 'english')),
              'total', round(sum(times.values()) * 50, 2), flush=True)
    r.inputs.cache_clear()
    r.r.load.cache_clear()
print('More than')

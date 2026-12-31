"""One shared setting per fold. Exclude both rows of a collection before choosing."""
import json
from pathlib import Path
import numpy as np

reference = json.load(open('bench/retrieval.json'))
published = next(r for r in reference['rows'] if r['engine'] == 'elasticsearch' and r['way'] == 'mixed')
sizes = {s: n for s, (d, n) in reference['sets'].items()}
sizes['us'] = 5000
modes = ('six', 'mixed')
readers = ('tiny', 'L6', 'ettin', 'english')
choices = ['base'] + [k + str(n) for k in readers for n in (20, 50)]
rows = {(s, m): {} for s in sizes for m in modes if s != 'us' or m == 'six'}
for path in sorted(Path('points').glob('*.json')):
    for s, i, mode, result in json.load(path.open()):
        subset = rows[s, mode]
        assert i not in subset
        subset[i] = result
values = {}
for (s, mode), records in rows.items():
    assert sorted(records) == list(range(sizes[s])), (s, mode, len(records))
    data = {k: np.array([records[i][k] for i in range(len(records))]) for k in records[0]}
    assert all(np.isfinite(a).all() for a in data.values())
    values[s, mode] = data


def compare(d):
    return d.mean(), 1.96 * d.std(ddof=1) / np.sqrt(len(d))


def gap(d):
    v, e = compare(d)
    return f'{v:+.2f} [{v-e:+.2f}, {v+e:+.2f}]'


def cpu(v, k):
    if k == 'base':
        return 0.
    if k.startswith('english'):
        return 285. if k.endswith('50') else 285 * (20 * 1.54 + 20 * 5.92) / (50 * 1.54 + 20 * 5.92)
    return v['g' + k].mean() * 19 / 3.734


def select(test):
    train = [(m, v) for (s, m), v in values.items() if s != test]

    def score(k):
        gains = [(m, (v[k] - v['base']).mean()) for m, v in train]
        if min(a for _, a in gains) < -.5:
            return (-1, 0, 0)
        wins = sum(d > h for d, h in [compare(v[k] - v['es']) for _, v in train])
        gain = np.mean([np.mean([a for p, a in gains if p == m]) for m in modes])
        return wins, gain, -np.mean([cpu(v, k) for _, v in train])

    return max(choices, key=score)


def average(ds):
    mean = np.mean([x.mean() for x in ds])
    half = np.linalg.norm([compare(x)[1] for x in ds]) / len(ds)
    return f'{mean:+.2f} [{mean-half:+.2f}, {mean+half:+.2f}]'


picks = {s: select(s) for s in sizes}
for (s, m), v in values.items():
    v['fold'] = v[picks[s]]
lost = [(s, m) for (s, m), v in values.items() if (v['fold'] - v['base']).mean() < -.5]
print('# Which reader works across collections?\n')
print('Choices with each collection left out', picks)
print('\nHeld-out losses over half a point', lost or 'none')
for mode in modes:
    by = {s: v for (s, m), v in values.items() if m == mode}
    eight = [v for s, v in by.items() if s != 'us']
    print('\n##', 'Rule 6' if mode == 'six' else 'Words and meaning', '\n')
    if mode == 'mixed':
        print('Paired ES results use the saved unrotated lists (86e588056, 52.17). The later published ES run uses rotated vectors (52.86). Its individual rankings were not retained.\n')
        print('| Set | Published ES | Held-out change vs published ES, unpaired |')
        print('|---|---:|---:|')
        for s, v in by.items():
            ref = published['sets'][s][0]
            print('|', s, '|', f'{ref:.2f}', '|', f'{v["fold"].mean() - ref:+.2f}', '|')
        ref = published['mean'][0]
        change = np.mean([v['fold'].mean() for v in eight]) - ref
        print(f'| Mean of eight | {ref:.2f} | {change:+.2f} |\n')
    print('| Set | ES | Input | Tiny | L6 | Ettin | English | Held out | vs ES, 95% | vs input, 95% |')
    print('|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|')
    main = ['es', 'base', 'tiny50', 'L650', 'ettin50', 'english50', 'fold']
    for s, v in by.items():
        print('|', s, '|', ' | '.join(f'{v[k].mean():.2f}' for k in main), '|',
              gap(v['fold'] - v['es']), '|', gap(v['fold'] - v['base']), '|')
    print('| Mean of eight |', ' | '.join(f'{np.mean([v[k].mean() for v in eight]):.2f}' for k in main), '|',
          average([v['fold'] - v['es'] for v in eight]), '|', average([v['fold'] - v['base'] for v in eight]), '|')
    print('\n| Reader | Mean of eight | vs input | vs ES | CPU ms | Lowest gain | Lower bound above ES |')
    print('|---|---:|---:|---:|---:|---|---:|')
    for k in choices:
        low, name = min(((v[k] - v['base']).mean(), s) for s, v in by.items())
        wins = sum(d > h for d, h in [compare(v[k] - v['es']) for v in by.values()])
        print('|', k, '|', f'{np.mean([v[k].mean() for v in eight]):.2f}', '|',
              average([v[k] - v['base'] for v in eight]), '|', average([v[k] - v['es'] for v in eight]), '|',
              f'{np.mean([cpu(v, k) for v in eight]):.1f}', '|', name, f'{low:+.2f}', '|', wins, '/', len(by), '|')
    print('\n### Change from reading 20 instead of 50\n')
    print('| Set | Tiny | L6 | Ettin | English |\n|---|---:|---:|---:|---:|')
    for s, v in by.items():
        print('|', s, '|', ' | '.join(gap(v[k + '20'] - v[k + '50']) for k in readers), '|')
    print('| Mean of eight |', ' | '.join(average([v[k + '20'] - v[k + '50'] for v in eight]) for k in readers), '|')
    print('\n### Reference CPU cost on hosted runners\n')
    print('Batch CPU milliseconds per question including pair tokenization. Uses each partition’s observed CPU time per distinct pair times the real candidate counts, with model loading excluded. No claim about latency in sic.\n')
    for k in choices:
        if k.startswith(('tiny', 'L6', 'ettin')):
            print(k, f'{np.mean([v["cpu" + k].mean() for v in eight]):.1f} ms', '  ')
    print('\n### All paired changes\n')
    print('| Set | Reader | nDCG | vs input | vs ES | CPU ms |\n|---|---|---:|---:|---:|---:|')
    for s, v in by.items():
        for k in choices:
            print('|', s, '|', k, '|', f'{v[k].mean():.2f}', '|', gap(v[k] - v['base']), '|',
                  gap(v[k] - v['es']), '|', f'{cpu(v, k):.1f}', '|')
print('\nCPU estimates are processor time, scaled by projection and attention work from 19 ms for English at 310 tokens on VNNI. English 50 uses a measured 285 ms total, 20 scales by byte budgets. No concurrency guarantee.')
print('\nIntervals use 1.96 paired standard errors by query, combined across the eight independent sets for means. No correction for choosing a reader or testing many sets. The shop has words only. Scores use the fixed saved candidates, with all unjudged gains zero.')

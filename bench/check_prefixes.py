"""Check the saved prefixes against their own measurement runs, without loading a model."""
from pathlib import Path
import json
import numpy as np
from score import each

HERE = Path(__file__).parent
TABLE = json.loads((HERE / 'retrieval.json').read_text())
ARCHIVE = json.loads((HERE / 'prefixes/elasticsearch.json').read_text())


def baseline_scores(name, mode, prefixes, gold):
    baseline = each(prefixes[mode], gold)[:, 0]
    rival = each(prefixes['es' if mode == 'six' else 'other'], gold)[:, 0]
    if mode == 'six':
        assert np.allclose(np.column_stack((baseline, rival)), prefixes['expected'], atol=1e-8, rtol=0), name
    else:
        # The public table switched to rotated client vectors at 3bff5c61a.
        # The built-in row stayed the same. The retained Elasticsearch prefixes predate that change.
        rows = {(r['engine'], r['way']): r for r in TABLE['rows']}
        idx = list(TABLE['sets']).index(name)
        assert rows['elasticsearch', 'mixed']['weights'][idx] == ARCHIVE['weights'][name]
        for label, actual, expected in [
            ('built-in', baseline.mean(), rows['sic', 'built-in mixed']['sets'][name][0]),
            ('archived Elasticsearch', rival.mean(), ARCHIVE['ndcg'][name]),
        ]:
            assert abs(actual - expected) < 1e-7, (name, label, actual, expected)
    print(name, mode, 'baseline', baseline.mean(), 'ES', rival.mean(), flush=True)
    return baseline, rival

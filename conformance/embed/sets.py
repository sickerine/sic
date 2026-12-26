"""Public judged sets of scientific papers: scifact, nfcorpus, scidocs, litsearch, trec-covid, and
CURE in English, Spanish and French (cure-en, cure-es, cure-fr; for research only, CC BY-NC).

`load(name)` gives lists that belong together: `title`, `text` and `ids` of the documents; `query`, `qid`,
`judged` (document number to grade) and `skip` (the document a question is itself, never counted as found)
of the questions. Sets are downloaded once and kept in the folder SIC_SETS.
"""
import os
import pickle
import sys

FOLDER = os.environ.get('SIC_SETS', os.path.expanduser('~/.cache/sic-sets'))


def download(name):
    from datasets import load_dataset
    if name == 'litsearch':
        return [load_dataset('mteb/LitSearchRetrieval', part)['test'] for part in ('corpus', 'queries', 'qrels')]
    if name.startswith('cure-'):
        import pandas
        from huggingface_hub import hf_hub_download

        def part(kind, language):
            file = f'{language}-{kind}/all-00000-of-00001.parquet'
            return pandas.read_parquet(hf_hub_download('mteb/CUREv1', file, repo_type='dataset')).to_dict('records')
        return part('corpus', 'en'), part('queries', name[5:]), part('qrels', name[5:])
    return [load_dataset('mteb/' + name, part)[split]
            for part, split in (('corpus', 'corpus'), ('queries', 'queries'), ('default', 'test'))]


def build(name):
    corpus, queries, grades = download(name)
    number, title, text = {}, [], []
    for row in corpus:
        number[str(row['_id'])] = len(title)
        title.append((row.get('title') or '').strip())
        text.append((row['text'] or '').strip())
    judged = {}
    for row in grades:
        document = number.get(str(row['corpus-id']))
        if row['score'] > 0 and document is not None:
            judged.setdefault(str(row['query-id']), {})[document] = float(row['score'])
    asked = [(str(row['_id']), row['text']) for row in queries if str(row['_id']) in judged]
    return dict(title=title, text=text, ids=list(number), qid=[i for i, _ in asked], query=[q for _, q in asked],
                judged=[judged[i] for i, _ in asked], skip=[number.get(i) for i, _ in asked])


def load(name):
    file = os.path.join(FOLDER, name + '.pkl')
    if not os.path.exists(file):
        os.makedirs(FOLDER, exist_ok=True)
        built = build(name)
        with open(file, 'wb') as out:
            pickle.dump(built, out)
    with open(file, 'rb') as kept:
        return pickle.load(kept)


def texts(loaded, title_only=False):
    """What's searched of each document: title and abstract with a space between, or the title alone."""
    if title_only:
        return loaded['title']
    return [(title + ' ' + text).strip() for title, text in zip(loaded['title'], loaded['text'])]


if __name__ == '__main__':
    for name in sys.argv[1:]:
        loaded = load(name)
        print(name, len(loaded['title']), 'documents,', len(loaded['query']), 'questions,',
              round(sum(map(len, loaded['judged'])) / len(loaded['judged']), 1), 'right answers each')

"""Public judged sets. Scientific papers in English: scifact, nfcorpus, scidocs, litsearch, trec-covid.
In other languages: neuclir-zh and neuclir-en (abstracts in Chinese, asked in Chinese or English), CURE asked
in English, Spanish and French (cure-en, cure-es, cure-fr; for research only, CC BY-NC), and miracl-ar to
miracl-zh, passages of Wikipedia in 18 languages: 200 questions, all passages judged for them, and others up
to 50,000.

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
    if name == 'antique':
        import urllib.request

        def lines(file):
            ask = urllib.request.Request('https://ciir.cs.umass.edu/downloads/Antique/' + file, headers={'User-Agent': 'sic-bench'})
            with urllib.request.urlopen(ask, timeout=300) as answer:
                return [line for line in answer.read().decode('utf-8').splitlines() if line.strip()]
        corpus = [dict(_id=i, title='', text=t) for i, t in (line.split('\t', 1) for line in lines('antique-collection.txt'))]
        queries = [dict(_id=i, text=t) for i, t in (line.split('\t', 1) for line in lines('antique-test-queries.txt'))]
        grades = [{'query-id': q, 'corpus-id': d, 'score': int(g) - 1} for q, _, d, g in (line.split() for line in lines('antique-test.qrel'))]
        return corpus, queries, grades
    if name.startswith('neuclir-'):
        return neuclir({'zh': 'zho', 'en': 'eng'}[name[8:]])
    if name.startswith('miracl-'):
        return miracl(name[7:])
    return [load_dataset('mteb/' + name, part)[split]
            for part, split in (('corpus', 'corpus'), ('queries', 'queries'), ('default', 'test'))]


def neuclir(language):
    import gzip
    import json
    from huggingface_hub import hf_hub_download

    def lines(file):
        with open(hf_hub_download('neuclir/tech', 'data/' + file, repo_type='dataset')) as rows:
            return [row.rstrip('\n') for row in rows]
    with gzip.open(hf_hub_download('neuclir/csl', 'data/csl.jsonl.gz', repo_type='dataset')) as rows:
        corpus = [{'_id': d['doc_id'], 'title': d['title'], 'text': d['abstract']} for d in map(json.loads, rows)]
    queries = [dict(zip(('_id', 'text'), row.split('\t'))) for row in lines(language + '.tsv')]
    grades = [row.split() for row in lines('qrels.gains.txt')]
    return corpus, queries, [{'query-id': q, 'corpus-id': d, 'score': int(grade)} for q, _, d, grade in grades]


def miracl(language):
    import random
    import pandas
    from huggingface_hub import hf_hub_download

    def part(kind):
        file = f'{language}-{kind}/dev-00000-of-00001.parquet'
        rows = pandas.read_parquet(hf_hub_download('mteb/MIRACLRetrievalHardNegatives', file, repo_type='dataset'))
        return rows.rename(columns={'id': '_id'}).to_dict('records')
    corpus, queries, grades = part('corpus'), part('queries'), part('qrels')
    pick = random.Random(3)
    answered = {row['query-id'] for row in grades if row['score'] > 0}
    queries = [row for row in queries if row['_id'] in answered]
    pick.shuffle(queries)
    asked = {row['_id'] for row in queries[:200]}
    grades = [row for row in grades if row['query-id'] in asked]
    judged = {row['corpus-id'] for row in grades}
    others = [row['_id'] for row in corpus if row['_id'] not in judged]
    pick.shuffle(others)
    kept = judged | set(others[:50000 - len(judged)])
    return [row for row in corpus if row['_id'] in kept], queries, grades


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

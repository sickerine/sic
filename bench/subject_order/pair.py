"""Compares searches in two stores of the same papers, loaded in arrival order and in order of their subjects.

    pair.py check SIC       whether this machine can count
    pair.py pack            arrival/papers and leaves.bin of order.py make global/papers
    pair.py compare SIC     1,000 searches in arrival/store and global/store, warm and cold; the same command goes on after a stop

large.py loads both stores. PYTHONPATH has to include bench."""
import gzip, hashlib, json, os, shutil, statistics, sys, tempfile, time
from contextlib import ExitStack
from pathlib import Path
import bench, cold_words

here = Path(__file__).resolve().parent
names = ('arrival', 'global')
N = 10_300_310

def check(server):
    if not __debug__ or os.sysconf('SC_PAGE_SIZE') != 4096:
        raise SystemExit('Use 4096 byte pages and normal Python checks')
    with ExitStack() as stack:
        cold_words.counters(stack)
        f = stack.enter_context(tempfile.NamedTemporaryFile(dir='.'))
        f.write(os.urandom(65536))
        f.flush()
        os.fsync(f.fileno())
        assert cold_words.resident(f.name).count(1) == 16
        assert cold_words.evict([f.name])
        assert cold_words.io(['self']) >= 0

def inputs(side):
    return sorted((Path(side) / 'papers').glob('*.ndjson.gz'))

def ordered(lines, labels, tmp):
    """The same stable order as order.py with compressed temporary files."""
    buffers = [bytearray() for _ in range(4096)]
    def flush(i):
        if buffers[i]:
            with (tmp / str(i)).open('ab') as f:
                f.write(gzip.compress(buffers[i], compresslevel=1, mtime=0))
            buffers[i].clear()
    for j, line in enumerate(lines):
        i = int(labels[j])
        buffers[i].extend(line)
        if len(buffers[i]) >= 262144:
            flush(i)
    for i in range(4096):
        flush(i)
        path = tmp / str(i)
        if path.exists():
            with gzip.open(path) as stream:
                yield from stream
            path.unlink()

def pack():
    # Keep each batch size. Check the output independently against a stable argsort.
    import numpy as np
    labels = np.fromfile('leaves.bin', dtype='<u2')
    assert len(labels) == N and labels.max() < 4096
    order = np.argsort(labels, kind='stable')
    digests = bytearray()
    sizes = []
    def arrival():
        for f in inputs('arrival'):
            with gzip.open(f) as stream:
                before = len(digests)
                for line in stream:
                    digests.extend(hashlib.sha256(line).digest())
                    yield line
                sizes.append((len(digests)-before)//32)
    out = Path('global/papers')
    out.mkdir(parents=True)
    with tempfile.TemporaryDirectory(dir='.') as tmp:
        sorted_lines = ordered(arrival(), labels, Path(tmp))
        first = next(sorted_lines)
        assert len(digests) == 32*N and len(sizes) == len(inputs('arrival'))
        j = 0
        for path,size in zip(inputs('arrival'), sizes):
            with gzip.GzipFile(str(out/path.name), 'wb', compresslevel=6, mtime=0) as f:
                for _ in range(size):
                    line = first if j == 0 else next(sorted_lines)
                    i = int(order[j])*32
                    if hashlib.sha256(line).digest() != digests[i:i+32]:
                        raise ValueError(f'wrong line {j}')
                    f.write(line)
                    j += 1
        if j != N or next(sorted_lines,None) is not None:
            raise ValueError('row count')
    Path('packed.ok').write_text(str(j))

def run(server, side, queries, cold):
    data = Path(side,'store/data').resolve()
    files = [str(p) for p in data.rglob('*') if p.suffix in ('.seg','.part')]
    assert files and not (data/'indexes/0/joining').exists()
    with ExitStack() as stack:
        folder = stack.enter_context(tempfile.TemporaryDirectory(dir='.'))
        shutil.copytree(data, folder + '/data', copy_function=cold_words.copy)
        if cold:
            if not cold_words.evict(files):
                raise RuntimeError('eviction failed')
        else:
            for p in files:
                with open(p, 'rb') as stream:
                    while stream.read(8 << 20):
                        pass
        count = cold_words.counters(stack)
        process, client, _ = bench.start(server, folder, '--log-level', 'ERROR')
        stack.callback(bench.stop, process)
        assert client.ask('GET', '/indexes/docs/stats')['numberOfDocuments'] == N
        pids = bench.processes(process)
        def search(body):
            return client.ask('POST', '/indexes/docs/search', body)
        search('{"q":"","limit":1}')
        time.sleep(.05)
        def cached():
            return sum(cold_words.resident(f).count(1) for f in files)
        base = cached() if cold else None
        opened = cold_words.io(pids)
        if not cold:
            for body in queries:
                cold_words.answer(search(body))
        result = []
        for body in queries:
            read, major, n, start = cold_words.io(pids), cold_words.faults(pids), count(), bench.clock()
            reply = search(body)
            ms = (bench.clock()-start)*1000
            instructions = count()-n
            if cold:
                time.sleep(.05)
            row = dict(ms=ms, instructions=instructions, read=cold_words.io(pids)-read,
                       faults=cold_words.faults(pids)-major, answer=cold_words.answer(reply),
                       hits=reply['estimatedTotalHits'])
            if cold:
                row.update(pages=cached()-base, opening=opened, opening_pages=base)
            result.append(row)
        return result

def compare(server):
    assert os.sysconf('SC_PAGE_SIZE') == 4096
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    questions = json.loads((here/'questions.json').read_text())
    assert len(questions) == 1000
    bodies = [json.dumps(q) for q in questions]
    work = Path('results')
    work.mkdir(exist_ok=True)
    meta = dict(binary=hashlib.sha256(Path(server).read_bytes()).hexdigest(),
                questions=questions, stores=[])
    for side in names:
        folder = Path(side,'store')
        info = json.loads((folder/'at-rest.json').read_text())
        assert info['documents'] == N
        meta['stores'].append([info, [(str(p),p.stat().st_size,p.stat().st_mtime_ns)
                              for p in sorted((folder/'data').rglob('*')) if p.suffix in ('.seg','.part')]])
    # A store's name for its version is large.py's, which isn't what the server says of itself.
    assert len({info['written by'] for info,_ in meta['stores']}) == 1
    config = work/'inputs.json'
    if config.exists() and json.loads(config.read_text()) != meta:
        raise ValueError('inputs changed')
    cold_words.save(config, json.dumps(meta))
    rows = {s:[] for s in names}
    for turn in range(3):
        for side in names[::(-1)**turn]:
            path = work/f'warm-{turn}-{side}.json'
            if not path.exists():
                cold_words.save(path,json.dumps(run(server,side,bodies,False)))
            rows[side].append(json.loads(path.read_text()))
    for turn in range(2):
        for j, body in enumerate(bodies):
            for side in names[::(-1)**(j+turn)]:
                path = work/f'cold-{turn}-{j}-{side}.json'
                if not path.exists():
                    cold_words.save(path,json.dumps(run(server,side,[body],True)[0]))
    means = {}
    for side in names:
        warm = list(zip(*rows[side]))
        assert len(warm) == len(questions)
        cold = [[json.loads((work/f'cold-{turn}-{j}-{side}.json').read_text()) for turn in range(2)]
                for j in range(len(bodies))]
        for j,(a,b) in enumerate(zip(warm,cold)):
            if len({r['answer'] for r in (*a,*b)}) != 1:
                raise ValueError(f'unstable reply {side} {j}')
        clean = [[r for r in runs if not r['faults'] and not r['read']] for runs in warm]
        if not all(clean):
            raise ValueError('warm search needed disk in every round')
        means[side] = {f'{label}_{k}':statistics.mean(statistics.median(r[k] for r in runs) for runs in samples)
                       for label,samples,keys in [('warm',clean,['instructions','ms']),
                       ('cold',cold,['ms','read','pages','opening','opening_pages'])] for k in keys}
    diffs = [j for j,(a,b) in enumerate(zip(rows['arrival'][0],rows['global'][0])) if a['answer'] != b['answer']]
    if diffs:
        # Keep this extra diagnostic outside both measurements.
        evidence = {side:{} for side in names}
        for side in names:
            with tempfile.TemporaryDirectory(dir='.') as folder:
                shutil.copytree(Path(side,'store/data'), folder+'/data', copy_function=cold_words.copy)
                process, client, _ = bench.start(server, folder, '--log-level', 'ERROR')
                try:
                    for j in diffs:
                        q = dict(questions[j], attributesToRetrieve=['id','title'], showRankingScoreDetails=True)
                        evidence[side][j] = client.ask('POST', '/indexes/docs/search', json.dumps(q))
                finally:
                    bench.stop(process)
        cold_words.save(work/'differences.json',json.dumps(evidence))
    summary = dict(means=means, savings={k:1-means['global'][k]/a for k,a in means['arrival'].items() if a}, different=diffs)
    cold_words.save(work/'summary.json', json.dumps(summary,indent=2))
    print(summary,flush=True)

if __name__ == '__main__':
    {'check':check,'pack':pack,'compare':compare}[sys.argv[1]](*sys.argv[2:])

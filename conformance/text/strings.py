"""Writes every string in files of JSON, one document per line or one array of them, as JSON, one per line.

usage: strings.py BYTES FILE... > strings     stops after so many bytes
"""

import json, sys
from compare import strings

left = int(sys.argv[1])
for name in sys.argv[2:]:
    with open(name) as f:
        first = f.read(1)
        f.seek(0)
        for d in json.load(f) if first == "[" else map(json.loads, f):
            for s in strings(d):
                line = json.dumps(s, ensure_ascii=False) + "\n"
                left -= len(line.encode())
                if left < 0:
                    sys.exit()
                sys.stdout.write(line)

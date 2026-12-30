#!/usr/bin/env python3
"""Compares the pieces that sic cuts texts into with those of the original tokenizer.

    pieces.py SIC_EMBED TOKENIZER [TEXTS]

SIC_EMBED is the built program (`blood build --release sic.programs.embed.main -o sic-embed`), TOKENIZER a
model's tokenizer.json and TEXTS a file with a text on each line; without it, every character by
itself and between letters, and 200,000 random texts.
"""
import random
import subprocess
import sys

from tokenizers import Tokenizer

program, path = sys.argv[1:3]
original = Tokenizer.from_file(path)
original.no_truncation()
original.no_padding()


def random_texts():
    characters = [chr(c) for c in range(0x110000) if not 0xD800 <= c < 0xE000]
    for a in range(0, len(characters)):
        yield "ab" + characters[a] + "cd " + characters[a]
    r = random.Random(1)
    words = [w[2:] if w.startswith("##") else w for w in original.get_vocab()]
    # Mostly characters that something happens to.
    special = [t.content for t in original.get_added_tokens_decoder().values()]
    odd = [c for c in characters if ord(c) < 0x3100 or c.isupper() or not c.isalnum() and ord(c) < 0x20000]
    for _ in range(200_000):
        parts = []
        for _ in range(r.randrange(20)):
            k = r.random()
            if k < 0.5:
                w = r.choice(words)
                parts.append(w.upper() if r.random() < 0.2 else w)
            elif k < 0.6:
                parts.append("".join(r.choices("abcdefghijklmnopqrstuvwxyzABCDEFGHIJ0123456789", k=r.randrange(1, 130 if r.random() < 0.1 else 20))))
            elif k < 0.8:
                parts.append("".join(r.choices(odd, k=r.randrange(1, 4))))
            elif k < 0.85:
                parts.append(chr(r.randrange(0xAC00, 0xD7A4)))
            elif k < 0.9:
                parts.append(r.choice([*special, "[sep]", "[", "]", "<", "<s"]))
            else:
                parts.append(r.choice(" \t\n\r.,-()'\"#"))
            if r.random() < 0.4:
                parts.append(" " * r.choice([1, 1, 1, 2, 3]))
        yield "".join(parts)


texts = [x.rstrip("\n") for x in open(sys.argv[3], newline="\n")] if len(sys.argv) > 3 else list(random_texts())
wrong = pieces = 0
for a in range(0, len(texts), 100_000):
    part = texts[a : a + 100_000]
    lines = "".join(t.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r") + "\n" for t in part)
    out = subprocess.run([program, "pieces", path], input=lines.encode(), stdout=subprocess.PIPE, check=True).stdout.decode().split("\n")
    assert len(out) == len(part) + 1
    for text, got, want in zip(part, out, original.encode_batch(part, add_special_tokens=False)):
        got = [int(x) for x in got.split()]
        pieces += len(want.ids)
        if got != want.ids:
            wrong += 1
            if wrong <= 5:
                print("text", ascii(text), "\n  sic     ", got, "\n  original", want.ids)
print(f"{len(texts)} texts, {pieces} pieces, {wrong} texts differ")
sys.exit(wrong > 0)

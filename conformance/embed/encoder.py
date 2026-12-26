"""Compares the vectors of the encoder in `embed` with those of the original, run by Sentence
Transformers on the processor in single precision.

    encoder.py PROGRAM MODEL [COUNT]

PROGRAM is the built `sic.embed.main`, MODEL the folder of a model. The texts are abstracts and questions
of a judged set, then random ones of every length. Prints the largest difference in any number and the
smallest cosine.
"""
import os
import random
import subprocess
import sys

import numpy as np
import torch
from sentence_transformers import SentenceTransformer

from sets import load, texts


def escape(text):
    return text.replace('\\', '\\\\').replace('\n', '\\n').replace('\r', '\\r').encode('utf-8', 'surrogatepass')


def main():
    program, folder, count = sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 400
    # Otherwise PyTorch keeps a copy of the weights for every length of text.
    torch.backends.mkldnn.enabled = False
    judged, random_ = load('scifact'), random.Random(1)
    asked = judged['query'][:count // 4] + random_.sample(texts(judged), count // 2)
    words = ' '.join(judged['text'][:200]).split()
    asked += ['', ' ', 'a', '\n']
    asked += [' '.join(random_.choices(words, k=random_.randrange(1, 600))) for _ in range(count - len(asked))]
    model = SentenceTransformer(folder, device='cpu', model_kwargs={'dtype': torch.float32})
    # Some models ask for less than they can read; the program always reads all of that.
    model.max_seq_length = model[0].auto_model.config.max_position_embeddings
    # One at a time, so that no text is filled up to the length of another.
    theirs = np.concatenate([model.encode([text], normalize_embeddings=True) for text in asked])
    out = subprocess.run([program, 'encoder', os.path.realpath(folder)], input=b'\n'.join(map(escape, asked)) + b'\n',
                         stdout=subprocess.PIPE, check=True).stdout
    ours = np.frombuffer(out, '<f4').reshape(theirs.shape)
    print(os.path.basename(os.path.normpath(folder)), len(asked), 'texts, largest difference %.2e, smallest cosine %.8f'
          % (np.abs(ours - theirs).max(), (ours.astype('f8') * theirs).sum(1).min()))


main()

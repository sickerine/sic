"""Compares the vectors of the encoder in `embed` with those of the original, run by Transformers on the
processor in single precision.

    encoder.py PROGRAM MODEL [COUNT]

PROGRAM is the built `sic.programs.embed.main`, MODEL the folder of a model as it is on the Hugging Face Hub. The
texts are abstracts and questions of a judged set, then random ones of every length. Prints the largest
difference in any number, in vectors made 1 long, and the smallest cosine.
"""
import json
import os
import random
import subprocess
import sys
import tempfile

import numpy as np
import torch
from tokenizers import Tokenizer
from transformers import AutoModel

from sets import load, texts


def escape(text):
    return text.replace('\\', '\\\\').replace('\n', '\\n').replace('\r', '\\r').encode('utf-8', 'surrogatepass')


def unit(rows):
    return rows / np.linalg.norm(rows, axis=1, keepdims=True)


def main():
    program, folder, count = sys.argv[1], os.path.realpath(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 400
    # Otherwise PyTorch keeps a copy of the weights for every length of text.
    torch.backends.mkldnn.enabled = False
    judged, random_ = load('scifact'), random.Random(1)
    asked = judged['query'][:count // 4] + random_.sample(texts(judged), count // 2)
    words = ' '.join(judged['text'][:200]).split()
    asked += ['', ' ', 'a', '\n', 'Größe über 5 µm', '東京は日本の首都です。', 'Что такое <s> ДНК?']
    asked += [' '.join(random_.choices(words, k=random_.randrange(1, 600))) for _ in range(count - len(asked))]
    # The tokenizer cuts texts if its file says so. What the model can't read is cut off after that,
    # the last piece included, as Meilisearch has it.
    tokenizer, model = Tokenizer.from_file(folder + '/tokenizer.json'), AutoModel.from_pretrained(folder, dtype=torch.float32).eval()
    tokenizer.no_padding()
    longest = model.config.max_position_embeddings - (2 if model.config.model_type == 'xlm-roberta' else 0)
    path = folder + '/1_Pooling/config.json'
    first = os.path.exists(path) and json.load(open(path))['pooling_mode_cls_token']
    theirs = []
    with torch.inference_mode():
        for text in asked:
            x = model(input_ids=torch.tensor([tokenizer.encode(text).ids[:longest]])).last_hidden_state[0]
            x = x[0] if first else x.mean(0)
            dense = folder + '/2_Dense/model.safetensors'
            if os.path.exists(dense):
                from safetensors.torch import load_file
                d = load_file(dense)
                x = d['linear.weight'].float() @ x + d['linear.bias'].float()
            theirs.append(x.numpy())
    with tempfile.TemporaryDirectory() as made:
        print(subprocess.run([program, 'prepare', folder, made + '/model'], stdout=subprocess.PIPE, check=True).stdout.decode().strip())
        out = subprocess.run([program, 'encoder', made + '/model'], input=b'\n'.join(map(escape, asked)) + b'\n',
                             stdout=subprocess.PIPE, check=True).stdout
    theirs = unit(np.stack(theirs))
    ours = unit(np.frombuffer(out, '<f4').reshape(len(asked), -1))
    if ours.shape != theirs.shape:
        # These come turned, so only the angles between them can be compared.
        ours, theirs = (x.astype('f8') @ x.T for x in (ours, theirs))
        return print(os.path.basename(folder), len(asked), 'texts, largest difference of a cosine %.2e' % np.abs(ours - theirs).max())
    print(os.path.basename(folder), len(asked), 'texts, largest difference %.2e, smallest cosine %.8f'
          % (np.abs(ours - theirs).max(), (ours.astype('f8') * theirs).sum(1).min()))


main()

"""Shared local passage extraction, embeddings, BM25 and rank fusion."""
import math
import re
from collections import Counter

import numpy as np

MODELS = ("nomic-embed-text", "qwen3-embedding:0.6b", "bge-m3")
TOKEN_PATTERN = re.compile(r"[a-z0-9]+")
RRF_K = 60


def tokenize(text):
    return TOKEN_PATTERN.findall(text.lower())


class BM25:
    def __init__(self, chunks, k1=1.5, b=0.75):
        self.k1 = k1
        self.b = b
        tokens = [tokenize(c["text"]) for c in chunks]
        self.lengths = np.array([len(t) for t in tokens], dtype=np.float64)
        self.average_length = float(np.mean(self.lengths))
        self.frequencies = [Counter(t) for t in tokens]
        self.df = Counter(term for counts in self.frequencies for term in counts)
        self.n = len(tokens)

    def rank(self, question):
        scores = np.zeros(self.n, dtype=np.float64)
        if not self.average_length:
            return []
        for term in set(tokenize(question)):
            frequency = np.array([row.get(term, 0) for row in self.frequencies])
            count = self.df.get(term, 0)
            if not count:
                continue
            idf = math.log(1 + (self.n - count + 0.5) / (count + 0.5))
            denominator = frequency + self.k1 * (1 - self.b + self.b * self.lengths / self.average_length)
            scores += idf * frequency * (self.k1 + 1) / denominator
        return [int(i) for i in np.argsort(-scores, kind="stable") if scores[i] > 0]


def fusion_scores(dense_order, lexical_order, k=RRF_K):
    scores = {}
    for order in (dense_order, lexical_order):
        for rank, index in enumerate(order, 1):
            scores[index] = scores.get(index, 0.0) + 1.0 / (k + rank)
    return scores

"""Retrieval for the compliance copilot.

A retriever is any function (query, k) -> list of chunks, best first.
The shipped pipeline is dense + BM25 candidates, unioned, then reranked
by a cross-encoder. build_search() assembles it.
"""

import collections
import json
import re
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi
from sentence_transformers import SentenceTransformer, CrossEncoder

ROOT = Path(__file__).resolve().parent.parent

MODEL = "BAAI/bge-small-en-v1.5"
RERANKER = "cross-encoder/ms-marco-MiniLM-L-6-v2"
DENSE_DEPTH = 50
BM25_DEPTH = 20


# ---------------------------------------------------------------- data

def load_chunks(path=None):
    path = path or ROOT / "data" / "chunks.jsonl"
    chunks = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    for i, c in enumerate(chunks):
        c["idx"] = i                       # identity, so the union can dedupe
    return chunks


def load_vectors(path=None):
    return np.load(path or ROOT / "data" / "embeddings.npy")


# ---------------------------------------------------------- retrievers

def make_dense(model, vectors, chunks):
    """Cosine similarity. Vectors are unit length, so this is a dot product."""
    # Row i of the vectors must be chunk i. If chunk.py was re-run without
    # embed.py, every dense result would silently point at the wrong chunk.
    if len(vectors) != len(chunks):
        raise RuntimeError(
            f"embeddings.npy has {len(vectors)} rows but chunks.jsonl has "
            f"{len(chunks)} chunks; re-run `python -m ingest.embed`")
    def search(query, k):
        q = model.encode([query], normalize_embeddings=True)[0]
        return [chunks[i] for i in np.argsort(-(vectors @ q))[:k]]
    return search


WORD = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")

def tokenize(text):
    """Lowercase word tokens. A hyphenated form emits both the joined version
    and its parts, so 'Section 35-A' and 'Section 35A' share the token '35a'."""
    out = []
    for t in WORD.findall(text.lower()):
        if "-" in t:
            out.append(t.replace("-", ""))
            out.extend(t.split("-"))
        else:
            out.append(t)
    return out


def make_bm25(chunks, field="embed_text"):
    """Keyword scoring: term frequency, inverse document frequency, length norm."""
    bm = BM25Okapi([tokenize(c.get(field, c["text"])) for c in chunks])
    def search(query, k):
        scores = bm.get_scores(tokenize(query))
        return [chunks[i] for i in np.argsort(-scores)[:k]]
    return search


def make_union(searches, depths):
    """Candidate generation for a reranker: gather, dedupe, don't rank."""
    def search(query, k):
        seen = {}
        for s, d in zip(searches, depths):
            for c in s(query, d):
                seen.setdefault(c["idx"], c)
        return list(seen.values())[:k]
    return search


def make_rrf(searches, k_rrf=60, depths=None, weights=None):
    """Reciprocal rank fusion. NOT in the shipped pipeline, kept as the record of
    a measured negative result: with weights=[3,1] a BM25-only chunk at rank 1
    scores 1/61 = 0.0164 while a dense chunk at rank 50 scores 3/110 = 0.0273, so
    BM25-only candidates could never enter the fused pool. See DECISIONS.md."""
    depths = depths or [50] * len(searches)
    weights = weights or [1.0] * len(searches)
    def search(query, k):
        fused, seen = collections.defaultdict(float), {}
        for s, d, w in zip(searches, depths, weights):
            for rank, c in enumerate(s(query, d), 1):
                fused[c["idx"]] += w / (k_rrf + rank)
                seen[c["idx"]] = c
        return [seen[i] for i in sorted(fused, key=lambda i: -fused[i])[:k]]
    return search


def make_reranker(base, model, depth=50, field="embed_text"):
    """Take `depth` candidates from `base`, score each jointly against the query,
    return them reordered. Must see more candidates than it returns."""
    def search(query, k):
        cands = base(query, depth)
        scores = model.predict([(query, c.get(field, c["text"])) for c in cands])
        return [cands[i] for i in np.argsort(-np.asarray(scores))[:k]]
    return search


# ------------------------------------------------------- shipped config

def build_search():
    """The shipped pipeline. Loads models and data; call once at startup.

    recall@5 0.64, recall@10 0.78, recall@50 0.93, MRR 0.57 on the golden set.
    """
    chunks = load_chunks()
    dense = make_dense(SentenceTransformer(MODEL), load_vectors(), chunks)
    bm25 = make_bm25(chunks)
    union = make_union([dense, bm25], [DENSE_DEPTH, BM25_DEPTH])
    return make_reranker(union, CrossEncoder(RERANKER),
                         depth=DENSE_DEPTH + BM25_DEPTH)
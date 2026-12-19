"""Retrieval evaluation harness.

Runs every registered retriever over the golden question set and reports
recall@k and MRR, per category. A retriever is any function
(query, k) -> list of chunks, best first.

Usage: python evals/harness.py
"""

import collections
import json
import re

import numpy as np
from rank_bm25 import BM25Okapi
from sentence_transformers import SentenceTransformer,CrossEncoder

MODEL = "BAAI/bge-small-en-v1.5"
RERANKER = "cross-encoder/ms-marco-MiniLM-L-6-v2"


# ---------------------------------------------------------------- data

def load():
    chunks = [json.loads(l) for l in open("data/chunks.jsonl", encoding="utf-8")]
    for i, c in enumerate(chunks):
        c["idx"] = i                       # identity, so fusion can dedupe
    vectors = np.load("data/embeddings.npy")
    golden = [json.loads(l) for l in open("evals/golden.jsonl", encoding="utf-8")]
    return chunks, vectors, golden


# ---------------------------------------------------------- retrievers

def make_dense(model, vectors, chunks):
    """Cosine similarity. Vectors are unit length, so this is a dot product."""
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

# def make_rrf(searches, k_rrf=60, depths=None, weights=None):
#     """Reciprocal rank fusion. depths and weights are per-retriever."""
#     depths = depths or [50] * len(searches)
#     weights = weights or [1.0] * len(searches)
#     def search(query, k):
#         fused, seen = collections.defaultdict(float), {}
#         for s, d, w in zip(searches, depths, weights):
#             for rank, c in enumerate(s(query, d), 1):
#                 fused[c["idx"]] += w / (k_rrf + rank)
#                 seen[c["idx"]] = c
#         return [seen[i] for i in sorted(fused, key=lambda i: -fused[i])[:k]]
#     return search

# def make_rrf(searches, k_rrf=60, depth=50):
#     """Reciprocal rank fusion. Scores are discarded; only positions count, so
#     agreement between retrievers beats confidence within one."""
#     def search(query, k):
#         fused, seen = collections.defaultdict(float), {}
#         for s in searches:
#             for rank, c in enumerate(s(query, depth), 1):
#                 fused[c["idx"]] += 1.0 / (k_rrf + rank)
#                 seen[c["idx"]] = c
#         return [seen[i] for i in sorted(fused, key=lambda i: -fused[i])[:k]]
#     return search


# ------------------------------------------------------------- scoring

def is_hit(chunk, answers):
    for a in answers:
        if chunk["filename"] != a["filename"]:
            continue
        if not chunk["page"] <= a["page"] <= chunk["page_end"]:
            continue
        if "contains" in a and a["contains"].lower() not in chunk["text"].lower():
            continue
        return True
    return False


def first_hit_rank(results, answers):
    """1-based rank of the first correct result, or None."""
    for i, c in enumerate(results, 1):
        if is_hit(c, answers):
            return i
    return None


def evaluate(search, golden, k=50):      # was 10
    rows = []
    for q in golden:
        if q["category"] == "unanswerable":
            continue                       # no correct passage; scored at generation
        results = search(q["question"], k)
        rows.append({"id": q["id"], "category": q["category"],
                     "rank": first_hit_rank(results, q["answers"])})
    return rows


def report(name, rows, ks=(5, 10, 50)):  # was (5, 10)
    def stats(subset):
        n = len(subset)
        s = {f"r@{k}": sum(1 for r in subset if r["rank"] and r["rank"] <= k) / n
             for k in ks}
        s["mrr"] = sum(1 / r["rank"] for r in subset if r["rank"]) / n
        s["n"] = n
        return s

    by = collections.defaultdict(list)
    for r in rows:
        by[r["category"]].append(r)

    print(f"\n=== {name} ===")
    print(f"{'category':12} {'n':>3} " + " ".join(f"{'r@'+str(k):>6}" for k in ks)
          + f" {'mrr':>6}")
    for cat in sorted(by):
        s = stats(by[cat])
        print(f"{cat:12} {s['n']:3} " + " ".join(f"{s['r@'+str(k)]:6.2f}" for k in ks)
              + f" {s['mrr']:6.2f}")
    s = stats(rows)
    print(f"{'ALL':12} {s['n']:3} " + " ".join(f"{s['r@'+str(k)]:6.2f}" for k in ks)
          + f" {s['mrr']:6.2f}")

    missed = [r["id"] for r in rows if not r["rank"]]
    if missed:
        print(f"not found in top {max(ks)}: {', '.join(missed)}")
    return s

def make_reranker(base, model, depth=50, field="embed_text"):
    """Take `depth` candidates from `base`, score each against the query
    jointly, return them reordered."""
    def search(query, k):
        cands = base(query, depth)
        scores = model.predict([(query, c.get(field, c["text"])) for c in cands])
        order = np.argsort(-np.asarray(scores))
        return [cands[i] for i in order[:k]]
    return search


# ---------------------------------------------------------------- main

if __name__ == "__main__":
    chunks, vectors, golden = load()
    model = SentenceTransformer(MODEL)
    reranker = CrossEncoder(RERANKER)

    dense = make_dense(model, vectors, chunks)

    # BM25 and rank fusion were measured and removed: no configuration beat dense,
    # and once reranking is applied, reranking the dense pool and the fused pool give
    # identical metrics on all 45 questions (reproduced with two rerankers).
    # See evals/results-bm25.json and evals/results-hybrid*.json.
    bm25 = make_bm25(chunks)
    # hybrid_w = make_rrf([dense, bm25], weights=[3, 1])

    union = make_union([dense, bm25], [50, 20])
    retrievers = {
        "dense": dense,
        "rerank-dense": make_reranker(dense, reranker, depth=50),
        "rerank-union": make_reranker(union, reranker, depth=70),
    }

    summary = {}
    for name, search in retrievers.items():
        rows = evaluate(search, golden)
        summary[name] = report(name, rows)
        with open(f"evals/results-{name}.json", "w", encoding="utf-8") as f:
            json.dump(rows, f, indent=1)

    print("\n=== comparison, ALL categories ===")
    print(f"{'retriever':14} {'r@5':>6} {'r@10':>6} {'r@50':>6} {'mrr':>6}")
    for name, s in summary.items():
        print(f"{name:14} {s['r@5']:6.2f} {s['r@10']:6.2f} {s['r@50']:6.2f} {s['mrr']:6.2f}")
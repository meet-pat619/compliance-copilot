"""Retrieval evaluation harness.

Runs every registered retriever over the golden question set and reports
recall@k and MRR, per category.

Usage: python -m evals.harness
"""

import collections
import json

from sentence_transformers import SentenceTransformer, CrossEncoder

from app.retrieval import (ROOT, MODEL, RERANKER, DENSE_DEPTH, BM25_DEPTH,
                           load_chunks, load_vectors, make_dense, make_bm25,
                           make_union, make_reranker)


def load_golden(path=None):
    path = path or ROOT / "evals" / "golden.jsonl"
    return [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]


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


def evaluate(search, golden, k=50):
    rows = []
    for q in golden:
        if q["category"] == "unanswerable":
            continue                       # no correct passage; scored at generation
        results = search(q["question"], k)
        rows.append({"id": q["id"], "category": q["category"],
                     "rank": first_hit_rank(results, q["answers"])})
    return rows


def report(name, rows, ks=(5, 10, 50)):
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


# ---------------------------------------------------------------- main

if __name__ == "__main__":
    chunks = load_chunks()
    golden = load_golden()
    reranker = CrossEncoder(RERANKER)

    dense = make_dense(SentenceTransformer(MODEL), load_vectors(), chunks)
    bm25 = make_bm25(chunks)
    union = make_union([dense, bm25], [DENSE_DEPTH, BM25_DEPTH])

    retrievers = {
        "dense": dense,
        "rerank-dense": make_reranker(dense, reranker, depth=DENSE_DEPTH),
        "rerank-union": make_reranker(union, reranker,
                                      depth=DENSE_DEPTH + BM25_DEPTH),
    }

    summary = {}
    for name, search in retrievers.items():
        rows = evaluate(search, golden)
        summary[name] = report(name, rows)
        with open(ROOT / "evals" / f"results-{name}.json", "w",
                  encoding="utf-8") as f:
            json.dump(rows, f, indent=1)

    print("\n=== comparison, ALL categories ===")
    print(f"{'retriever':14} {'r@5':>6} {'r@10':>6} {'r@50':>6} {'mrr':>6}")
    for name, s in summary.items():
        print(f"{name:14} {s['r@5']:6.2f} {s['r@10']:6.2f} {s['r@50']:6.2f} "
              f"{s['mrr']:6.2f}")
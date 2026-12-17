import json, collections
import numpy as np
from sentence_transformers import SentenceTransformer

MODEL = "BAAI/bge-small-en-v1.5"

def load():
    chunks = [json.loads(l) for l in open("data/chunks.jsonl", encoding="utf-8")]
    vectors = np.load("data/embeddings.npy")
    golden = [json.loads(l) for l in open("evals/golden.jsonl", encoding="utf-8")]
    return chunks, vectors, golden

def make_dense(model, vectors, chunks):
    """A retriever is any function (query, k) -> list of chunks, best first."""
    def search(query, k):
        q = model.encode([query], normalize_embeddings=True)[0]
        return [chunks[i] for i in np.argsort(-(vectors @ q))[:k]]
    return search

def is_hit(chunk, answers):
    return any(chunk["filename"] == a["filename"]
               and chunk["page"] <= a["page"] <= chunk["page_end"]
               for a in answers)

def first_hit_rank(results, answers):
    """1-based rank of the first correct result, or None."""
    for i, c in enumerate(results, 1):
        if is_hit(c, answers):
            return i
    return None

def evaluate(search, golden, k=10):
    rows = []
    for q in golden:
        if q["category"] == "unanswerable":
            continue                      # no correct passage exists; scored at generation
        results = search(q["question"], k)
        rows.append({"id": q["id"], "category": q["category"],
                     "rank": first_hit_rank(results, q["answers"])})
    return rows

def report(name, rows, ks=(5, 10)):
    def stats(subset):
        n = len(subset)
        s = {f"r@{k}": sum(1 for r in subset if r["rank"] and r["rank"] <= k) / n for k in ks}
        s["mrr"] = sum(1 / r["rank"] for r in subset if r["rank"]) / n
        s["n"] = n
        return s

    by = collections.defaultdict(list)
    for r in rows:
        by[r["category"]].append(r)

    print(f"\n=== {name} ===")
    print(f"{'category':12} {'n':>3} " + " ".join(f"{'r@'+str(k):>6}" for k in ks) + f" {'mrr':>6}")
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

if __name__ == "__main__":
    chunks, vectors, golden = load()
    model = SentenceTransformer(MODEL)

    retrievers = {"dense": make_dense(model, vectors, chunks)}

    for name, search in retrievers.items():
        rows = evaluate(search, golden)
        report(name, rows)
        with open(f"evals/results-{name}.json", "w", encoding="utf-8") as f:
            json.dump(rows, f, indent=1)
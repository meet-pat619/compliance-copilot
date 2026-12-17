import numpy as np
from sentence_transformers import SentenceTransformer

model = SentenceTransformer("BAAI/bge-small-en-v1.5")

PAIRS = [
    # paraphrase: different words, same meaning
    ("The Board shall review the compliance policy annually.",
     "The bank's board must check its compliance policy every year."),
    # unrelated: both from your corpus, different worlds
    ("The Board shall review the compliance policy annually.",
     "Rearing of dairy animals, poultry birds and small ruminants."),
    # domain synonym: what keyword search misses
    ("credit facilities for farmers",
     "Kisan Credit Card scheme"),
    # the weakness: two different sections look nearly the same
    ("Section 35A of the Banking Regulation Act, 1949",
     "Section 45-L of the Reserve Bank of India Act, 1934"),
]

def cosine(a, b):
    """Cosine similarity, by hand: dot product over the product of lengths."""
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))

for left, right in PAIRS:
    va, vb = model.encode([left, right])
    mine = cosine(va, vb)
    theirs = float(model.similarity(va, vb))      # the library's own score
    print(f"{mine:.3f}  (library {theirs:.3f})  {left[:42]!r} vs {right[:42]!r}")

print(f"\nvector length: {len(va)} numbers")
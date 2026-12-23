import json, time
import numpy as np
from sentence_transformers import SentenceTransformer

MODEL = "BAAI/bge-small-en-v1.5"

def load_chunks(path="data/chunks.jsonl"):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f]

def embed_chunks(model, chunks):
    t = time.time()
    vectors = model.encode(
        [c.get("embed_text", c["text"]) for c in chunks],   # was: [c["text"] for c in chunks],
        batch_size=32,
        normalize_embeddings=True,   # unit length: cosine becomes a plain dot product
        show_progress_bar=True,
    )
    print(f"{len(vectors)} vectors x {vectors.shape[1]} dims in {time.time() - t:.0f}s")
    return vectors.astype(np.float32)

def search(query, model, vectors, chunks, k=5):
    q = model.encode([query], normalize_embeddings=True)[0]
    scores = vectors @ q                      # one matrix multiply, all 1,521 at once
    for i in np.argsort(-scores)[:k]:
        c = chunks[i]
        print(f"  {scores[i]:.3f}  {c['filename']} p{c['page']} [{c['type']}]")
        print(f"         {c['text'][:140].strip()}...")

if __name__ == "__main__":
    chunks = load_chunks()
    model = SentenceTransformer(MODEL)
    vectors = embed_chunks(model, chunks)
    np.save("data/embeddings.npy", vectors)

    for query in [
        "who is responsible for compliance in a bank?",
        "what credit can banks give to farmers?",
        "Section 35A of the Banking Regulation Act",
    ]:
        print(f"\nQ: {query}")
        search(query, model, vectors, chunks)
import json
from sentence_transformers import SentenceTransformer

model = SentenceTransformer("BAAI/bge-small-en-v1.5")
limit = model.max_seq_length                       # 512, read from the model

chunks = [json.loads(l) for l in open("data/chunks.jsonl", encoding="utf-8")]
counts = [len(model.tokenizer(c["embed_text"])["input_ids"]) for c in chunks]

over = [(n, c) for n, c in zip(counts, chunks) if n > limit]
print(f"limit {limit}, longest {max(counts)}, over the limit: {len(over)} of {len(chunks)}")
for n, c in sorted(over, key=lambda x: -x[0]):
    print(f"  {n} tokens  {c['type']}  {c['filename']} p{c['page']}")
import json, collections, pymupdf

kept, tables = collections.Counter(), collections.Counter()
for line in open("data/parsed.jsonl", encoding="utf-8"):
    r = json.loads(line)
    kept[r["filename"]] += len(r["text"])
    if r["type"] == "table":
        tables[r["filename"]] += 1

for name in sorted(kept):
    with pymupdf.open(f"data/raw/{name}") as doc:
        raw = sum(len(p.get_text()) for p in doc)
    print(f"{name:52} kept {kept[name] / raw:5.0%} of raw text   tables={tables[name]}")
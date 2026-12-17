import json, collections

chunks = [json.loads(l) for l in open("data/chunks.jsonl", encoding="utf-8")]
pages = collections.defaultdict(set)
for c in chunks:
    for p in range(c["page"], c["page_end"] + 1):
        pages[c["filename"]].add(p)

rows = [json.loads(l) for l in open("evals/golden.jsonl", encoding="utf-8")]
ids = [r["id"] for r in rows]
assert len(ids) == len(set(ids)), "duplicate ids"

bad = 0
for r in rows:
    if r["category"] == "unanswerable":
        if r["answers"]:
            print(f"{r['id']}: unanswerable but has answers"); bad += 1
        continue
    if not r["answers"]:
        print(f"{r['id']}: no answers"); bad += 1
    for a in r["answers"]:
        if a["filename"] not in pages:
            print(f"{r['id']}: no such file {a['filename']}"); bad += 1
        elif a["page"] not in pages[a["filename"]]:
            print(f"{r['id']}: {a['filename']} has no page {a['page']}"); bad += 1

print(f"\n{len(rows)} questions, {bad} problems")
for cat, n in collections.Counter(r["category"] for r in rows).most_common():
    print(f"  {n:3}  {cat}")
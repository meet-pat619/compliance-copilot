import json, collections

def read(path):
    return [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]

chunks = read("data/chunks.jsonl")
by_file = collections.defaultdict(list)
for c in chunks:
    by_file[c["filename"]].append(c)

rows = read("evals/golden.jsonl")
ids = [r["id"] for r in rows]
assert len(ids) == len(set(ids)), "duplicate ids"

bad = ambiguous = pinned = total = 0
for r in rows:
    if r["category"] == "unanswerable":
        if r["answers"]:
            print(f"{r['id']}: unanswerable but has answers"); bad += 1
        continue
    if not r["answers"]:
        print(f"{r['id']}: no answers"); bad += 1
    for a in r["answers"]:
        total += 1
        cov = [c for c in by_file[a["filename"]]
               if c["page"] <= a["page"] <= c["page_end"]]
        if a["filename"] not in by_file:
            print(f"{r['id']}: no such file {a['filename']}"); bad += 1
        elif not cov:
            print(f"{r['id']}: {a['filename']} has no chunk on page {a['page']}"); bad += 1
        elif "contains" in a:
            pinned += 1
            if not any(a["contains"].lower() in c["text"].lower() for c in cov):
                print(f"{r['id']}: no chunk on p{a['page']} contains "
                      f"{a['contains']!r}"); bad += 1
        elif len(cov) > 1:
            ambiguous += 1

print(f"\n{len(rows)} questions, {bad} problems")
print(f"{pinned} of {total} answer locations pinned with 'contains'; "
      f"{ambiguous} still ambiguous")
for cat, n in collections.Counter(r["category"] for r in rows).most_common():
    print(f"  {n:3}  {cat}")
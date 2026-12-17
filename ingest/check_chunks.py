import json, collections

ch = [json.loads(l) for l in open("data/chunks.jsonl", encoding="utf-8")]

has_ch = sum(1 for c in ch if c.get("chapter"))
has_se = sum(1 for c in ch if c.get("section"))
print(f"chunks={len(ch)}  chapter={has_ch} ({has_ch/len(ch):.0%})"
      f"  section={has_se} ({has_se/len(ch):.0%})")

per, tot = collections.Counter(), collections.Counter()
for c in ch:
    tot[c["filename"]] += 1
    if c.get("chapter"):
        per[c["filename"]] += 1
print("\nlowest chapter coverage:")
for f in sorted(tot, key=lambda f: per[f] / tot[f])[:5]:
    print(f"  {per[f]/tot[f]:4.0%}  {f}  ({tot[f]} chunks)")

print("\nKCC page-4 purpose chunk, as embedded:")
for c in ch:
    if c["filename"] == "cb-kcc-scheme-2026.pdf" and c["type"] == "text" \
            and "Post-harvest" in c["text"]:
        print(" ", c.get("embed_text", "")[:260].replace("\n", " | "))
        break

est = sorted(len(c.get("embed_text", c["text"])) / 4 for c in ch)
over = sum(1 for e in est if e > 512)
print(f"\nembed_text est tokens: median {est[len(est)//2]:.0f}"
      f"  max {est[-1]:.0f}  over 512: {over}")
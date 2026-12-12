""" The idea is that any line appearing on at least half the pages is a header or footer, 
 so we detect it automatically instead of hard-coding it. """

import collections, re
import pymupdf
import pdfplumber
import json, csv

DEVANAGARI = re.compile(r"[\u0900-\u097F\ufffd]")      # Hindi letterhead / garbage
PAGE_NO = re.compile(r"^(page\s*)?\d{1,3}(\s*of\s*\d+)?$", re.I)

def page_texts(path):
    """One string per page, extracted with PyMuPDF."""
    with pymupdf.open(path) as doc:
        return [page.get_text() for page in doc]

def find_repeated_lines(pages, min_share=0.5):
    """Lines that appear on at least half the pages are headers/footers."""
    counts = collections.Counter()
    for text in pages:
        counts.update({ln.strip() for ln in text.splitlines() if ln.strip()})
    cutoff = max(2, int(len(pages) * min_share))
    return {ln for ln, c in counts.items() if c >= cutoff}

def clean_page(text, junk):
    kept = []
    for ln in text.splitlines():
        s = ln.strip()
        if not s or s in junk or PAGE_NO.match(s) or DEVANAGARI.search(s):
            continue
        kept.append(s)
    return "\n".join(kept)

def to_markdown(rows):
    clean = [[(c or "").replace("\n", " ").strip() for c in r] for r in rows]
    width = max(len(r) for r in clean)
    clean = [r + [""] * (width - len(r)) for r in clean]
    lines = ["| " + " | ".join(clean[0]) + " |", "|" + "---|" * width]
    lines += ["| " + " | ".join(r) + " |" for r in clean[1:]]
    return "\n".join(lines)

def extract_tables(path, min_rows=2, min_cols=2):
    """{page_index: [(bbox, markdown), ...]}; ignores tiny 'tables'."""
    out = {}
    with pdfplumber.open(path) as pdf:
        for i, page in enumerate(pdf.pages):
            found = []
            for t in page.find_tables():
                rows = t.extract()
                if len(rows) < min_rows or max(len(r) for r in rows) < min_cols:
                    continue
                found.append((t.bbox, to_markdown(rows)))
            if found:
                out[i] = found
    return out

def inside(block, bbox):
    """Is the centre of a PyMuPDF text block inside a table's bounding box?"""
    cx, cy = (block[0] + block[2]) / 2, (block[1] + block[3]) / 2
    return bbox[0] <= cx <= bbox[2] and bbox[1] <= cy <= bbox[3]

def prose_without_tables(path, page_index, table_bboxes):
    with pymupdf.open(path) as doc:
        blocks = doc[page_index].get_text("blocks")
    return "".join(b[4] for b in blocks
                   if not any(inside(b, bb) for bb in table_bboxes))

DOTS = re.compile(r"\.{5,}")

def is_toc(text):
    """A table-of-contents page has many dot-leader lines ('Chapter I ..... 2')."""
    lines = [l for l in text.splitlines() if l.strip()]
    return sum(bool(DOTS.search(l)) for l in lines) >= 5

def page_items(page, tables_on_page, junk):
    """Text blocks and tables for one page, in reading order."""
    bboxes = [bb for bb, _ in tables_on_page]
    items = []                                   # (y_position, kind, content)
    for b in page.get_text("blocks"):
        if b[6] != 0:                            # 0 = text block, 1 = image
            continue
        if any(inside(b, bb) for bb in bboxes):
            continue
        text = clean_page(b[4], junk)
        if text:
            items.append((b[1], "text", text))
    for bb, md in tables_on_page:
        items.append((bb[1], "table", md))
    items.sort(key=lambda x: x[0])
    return [(kind, content) for _, kind, content in items]

def parse_document(path):
    tables = extract_tables(path)
    records, skipped = [], 0
    with pymupdf.open(path) as doc:
        pages = [p.get_text() for p in doc]
        junk = find_repeated_lines(pages)
        for i, page in enumerate(doc):
            if is_toc(pages[i]):
                skipped += 1
                continue
            for kind, content in page_items(page, tables.get(i, []), junk):
                records.append({"page": i + 1, "type": kind, "text": content})
    return records, skipped

def main():
    with open("data/manifest.csv", encoding="utf-8") as f:
        meta = {r["filename"]: r for r in csv.DictReader(f)}
    with open("data/parsed.jsonl", "w", encoding="utf-8") as out:
        for name, m in sorted(meta.items()):
            records, skipped = parse_document(f"data/raw/{name}")
            for r in records:
                r.update(filename=name, title=m["title"],
                         category=m["category"], last_updated=m["last_updated"])
                out.write(json.dumps(r, ensure_ascii=False) + "\n")
            print(f"{name}: {len(records)} items, {skipped} TOC pages skipped")

if __name__ == "__main__":
    main()
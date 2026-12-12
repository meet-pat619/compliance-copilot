""" The idea is that any line appearing on at least half the pages is a header or footer, 
 so we detect it automatically instead of hard-coding it. """

import collections, re
import pymupdf
import pdfplumber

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

if __name__ == "__main__":
    path = "data/raw/cb-kcc-scheme-2026.pdf"
    tables = extract_tables(path)
    bboxes = [bb for bb, _ in tables[3]]          # page 4 = index 3
    print("PROSE (table removed):\n", prose_without_tables(path, 3, bboxes)[:600])
    print("\nTABLE:\n", tables[3][0][1][:400])
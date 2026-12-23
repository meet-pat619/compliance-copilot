import collections, json, re

META = ("filename", "title", "category", "last_updated")
JOIN_WORDS = ("and", "or", "to")
# a line that opens a new clause: "6.", "(a)", "(iv)", "A.", "Chapter II"
CLAUSE = re.compile(r"^(\d{1,3}\.|\([a-z]{1,4}\)|\([ivx]+\)|[A-Z]\.|Chapter\s+[IVX]+)(\s|$)")

def load_segments(path="data/parsed.jsonl"):
    docs = collections.OrderedDict()
    with open(path, encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            segs = docs.setdefault(r["filename"], [])
            meta = {k: r[k] for k in META}
            if r["type"] == "table":
                segs.append({"kind": "table", "page": r["page"], "text": r["text"], **meta})
            elif segs and segs[-1]["kind"] == "text":
                segs[-1]["lines"].append((r["page"], r["text"]))
            else:
                segs.append({"kind": "text", "lines": [(r["page"], r["text"])], **meta})
    return docs

def join_lines(lines, state=("", "")):
    """Lines -> text, offset->page, offset->(chapter, section), and the final state."""
    text, page_at, head_at = "", [], []
    chapter, section = state
    for page, block in lines:
        for k, ln in enumerate(block.split("\n")):
            ln = " ".join(ln.split())
            if not ln:
                continue
            if is_heading(ln):
                if CHAPTER.match(ln):
                    chapter, section = ln, ""
                elif SECTION.match(ln):
                    section = ln
            if k == 0 and text and CLAUSE.match(ln):
                text = text.rstrip(" ") + "\n\n"
            elif text.endswith("- ") and ln[0].islower() and ln.split()[0] not in JOIN_WORDS:
                text = text[:-1]
            page_at.append((len(text), page))
            head_at.append((len(text), chapter, section))
            text += ln + " "
    return text, page_at, head_at, (chapter, section)

def page_of(offset, page_at):
    page = page_at[0][1]
    for off, p in page_at:
        if off > offset:
            break
        page = p
    return page

def heading_at(offset, head_at):
    """The chapter and section in force at this character offset."""
    chapter = section = ""
    for off, ch, se in head_at:
        if off > offset:
            break
        chapter, section = ch, se
    return chapter, section

def context_line(meta, chapter, section):
    """One line of natural-language context, prepended before embedding."""
    parts = [meta["title"]]
    if chapter:
        parts.append(chapter)
    if section:
        parts.append(section)
    return " — ".join(parts)

def fixed_chunks(seg, size=1000, overlap=150, state=("", "")):
    text, page_at, head_at, state = join_lines(seg["lines"], state)
    meta = {k: seg[k] for k in META}
    out, i = [], 0
    while i < len(text):
        piece = text[i:i + size].strip()
        if piece:
            chapter, section = heading_at(i, head_at)
            out.append({**meta, "type": "text",
                        "chapter": chapter, "section": section,
                        "text": piece,
                        "embed_text": context_line(meta, chapter, section) + "\n\n" + piece,
                        "page": page_of(i, page_at),
                        "page_end": page_of(min(i + size, len(text)) - 1, page_at)})
        if i + size >= len(text):
            break
        i += size - overlap
    return out, state

def is_heading(piece):
    """Short line with no closing punctuation: 'B. Applicability', 'Chapter II - ...'."""
    t = piece.strip()
    return 0 < len(t) < 100 and t[-1] not in '.:;)\u2019\u201d"'

SEPARATORS = ["\n\n", ". ", " "]       # clause, sentence, word: tried in this order
MAX_CARRY = 200                        # longest heading run moved to the next chunk
CHAPTER = re.compile(r"^Chapter\s+[IVXL]+\b")
SECTION = re.compile(r"^[A-Z]\.\s+[A-Z]")

def split_text(text, size, seps=SEPARATORS):
    """Cut at the biggest boundary that works; pieces always rejoin into `text`."""
    if len(text) <= size:
        return [text]
    if not seps:
        return [text[i:i + size] for i in range(0, len(text), size)]
    sep, rest = seps[0], seps[1:]
    parts = text.split(sep)
    if len(parts) == 1:
        return split_text(text, size, rest)
    pieces = []
    for k, p in enumerate(parts):
        p = p + (sep if k < len(parts) - 1 else "")     # keep the separator
        pieces.extend(split_text(p, size, rest) if len(p) > size else [p])
    chunks, cur = [], []
    for p in pieces:                                     # merge small pieces up to `size`
        if cur and sum(len(x) for x in cur) + len(p) > size:
            # Never leave a heading or clause number dangling at the end of a chunk:
            # move it to the start of the next. Capped, because a run of lines with
            # no closing punctuation (a list of circulars, or words at the word
            # level) all look like headings, and carrying them shreds the text.
            carry, carried = [], 0
            while (len(cur) > 1 and is_heading(cur[-1])
                   and carried + len(cur[-1]) <= MAX_CARRY):
                carried += len(cur[-1])
                carry.insert(0, cur.pop())
            chunks.append("".join(cur))
            cur = carry
        cur.append(p)
    if cur:
        chunks.append("".join(cur))
    return chunks

def overlap_tail(prev, overlap):
    """Last ~overlap characters of the previous chunk, starting on a sentence or word."""
    tail = prev[-overlap:]
    cut = tail.find(". ")
    if cut != -1:
        return tail[cut + 2:]
    cut = tail.find(" ")
    return tail[cut + 1:] if cut != -1 else ""

def recursive_chunks(seg, size=1000, overlap=150, state=("", "")):
    text, page_at, head_at, state = join_lines(seg["lines"], state)
    meta = {k: seg[k] for k in META}
    out, start, prev, prev_raw = [], 0, "", ""
    for piece in split_text(text, size):
        body = piece.strip()
        if body:
            cut_inside = prev and not prev_raw.endswith("\n\n")
            lead = overlap_tail(prev, overlap) if cut_inside else ""
            first = max(0, start + (len(piece) - len(piece.lstrip())))
            chapter, section = heading_at(first, head_at)
            body_text = (lead + " " + body).strip()
            out.append({**meta, "type": "text",
                        "chapter": chapter, "section": section,
                        "text": body_text,
                        "embed_text": context_line(meta, chapter, section) + "\n\n" + body_text,
                        "page": page_of(first, page_at),
                        "page_end": page_of(start + len(piece) - 1, page_at)})
            prev, prev_raw = body, piece
        start += len(piece)
    return out, state

def table_context(meta, md, page, chapter="", section=""):
    """One line of natural-language context, prepended before embedding."""
    header = md.split("\n", 1)[0]
    cols = [c.strip() for c in header.strip("| ").split("|") if c.strip()]
    parts = [meta["title"]]
    if chapter:
        parts.append(chapter)
    if section:
        parts.append(section)
    line = " — ".join(parts) + f" — table on page {page}"
    return line + (", columns: " + ", ".join(cols) if cols else "")

def split_table(md, size=1500):
    """Cut a big Markdown table by rows; every piece repeats the header."""
    lines = md.split("\n")
    if len(md) <= size or len(lines) < 4:
        return [md]
    header, rows = "\n".join(lines[:2]), lines[2:]
    out, cur = [], []
    for row in rows:
        if cur and len(header) + sum(len(r) + 1 for r in cur) + len(row) > size:
            out.append(header + "\n" + "\n".join(cur))
            cur = []
        cur.append(row)
    if cur:
        out.append(header + "\n" + "\n".join(cur))
    return out

def chunk_document(segs, method="recursive"):
    chunks, state = [], ("", "")
    for seg in segs:
        meta = {k: seg[k] for k in META}
        if seg["kind"] == "table":
            chapter, section = state          # a table inherits the heading in force
            for piece in split_table(seg["text"]):
                chunks.append({**meta, "type": "table",
                               "chapter": chapter, "section": section,
                               "text": piece,
                               "embed_text": table_context(meta, piece, seg["page"],
                                                           chapter, section) + "\n\n" + piece,
                               "page": seg["page"], "page_end": seg["page"]})
        elif method == "recursive":
            new, state = recursive_chunks(seg, state=state)
            chunks.extend(new)
        else:
            new, state = fixed_chunks(seg, state=state)
            chunks.extend(new)
    return chunks

def report(name, chunks):
    text = [c for c in chunks if c["type"] == "text"]
    sizes = sorted(len(c["text"]) for c in chunks)
    lower = sum(c["text"][0].islower() for c in text)
    no_end = sum(c["text"].rstrip()[-1] not in ".:;)’”\"" for c in text)
    print(f"{name:9} {len(chunks):5} chunks | median {sizes[len(sizes)//2]:4} max {sizes[-1]:4} chars | "
          f"start lowercase: {lower/len(text):4.0%} | end without . : ; ) -> {no_end/len(text):4.0%}")

def build_all(method="recursive", path="data/parsed.jsonl"):
    docs = load_segments(path)
    return [c for segs in docs.values() for c in chunk_document(segs, method)]

if __name__ == "__main__":
    report("fixed", build_all("fixed"))
    chunks = build_all("recursive")
    report("recursive", chunks)
    with open("data/chunks.jsonl", "w", encoding="utf-8") as out:
        for c in chunks:
            out.write(json.dumps(c, ensure_ascii=False) + "\n")
    print(f"wrote {len(chunks)} chunks to data/chunks.jsonl")
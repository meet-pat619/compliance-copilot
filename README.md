# Compliance Copilot

Ask a question about Indian banking regulation in plain English, get an answer grounded
in RBI Master Directions with a citation you can open and check.

Retrieval is measured, not asserted: a 50-question golden set, per-category metrics, and
a record of two measurement defects that were found and corrected mid-build.

## What it does

```
POST /ask  {"question": "is poultry farming an allowed use of a Kisan Credit Card?"}
```

```json
{
  "answerable": true,
  "answer": "Yes. Poultry farming is permitted under the Kisan Credit Card as an allied
             activity under Animal Husbandry, which includes rearing of poultry birds.",
  "citations": [{
    "filename": "cb-kcc-scheme-2026.pdf",
    "title": "Reserve Bank of India [Commercial Banks - Kisan Credit Card (KCC) Scheme] Directions, 2026",
    "page": 4,
    "quote": "Animal Husbandry | Rearing of dairy animals / poultry birds / small ruminants; ..."
  }],
  "unverified": [],
  "took_ms": 2457
}
```

The model cites passage *numbers*, never filenames, so it cannot name a document that was
never retrieved. Every quote is checked as a verbatim substring of the passage it points
at. `unverified` lists any citation that failed that check — empty means every claim
traced back to real text.

Questions the corpus does not answer return `answerable: false` rather than an answer
assembled from the nearest irrelevant passage.

## Results

Measured on 50 hand-written questions (45 answerable, 5 deliberately out of corpus).

| Stage | recall@5 | recall@10 | recall@50 | MRR |
| --- | --- | --- | --- | --- |
| Dense only | 0.58 | 0.64 | 0.89 | 0.49 |
| + cross-encoder rerank | 0.60 | 0.73 | 0.89 | 0.55 |
| **+ BM25 union** | **0.64** | **0.78** | **0.93** | **0.57** |

By question type, for the shipped configuration:

| Category | n | recall@5 | recall@10 | recall@50 | MRR |
| --- | --- | --- | --- | --- | --- |
| spanning | 5 | 0.80 | 1.00 | 1.00 | 0.69 |
| identifier | 8 | 0.75 | 0.88 | 1.00 | 0.77 |
| numeric | 7 | 0.71 | 0.71 | 0.86 | 0.61 |
| vocabulary | 10 | 0.70 | 0.80 | 0.90 | 0.55 |
| entity | 8 | 0.62 | 0.88 | 0.88 | 0.60 |
| **table** | 7 | **0.29** | 0.43 | 1.00 | **0.19** |

Tables are the weak point and the number is reported rather than hidden: the right table
is in the candidate pool for every table question (recall@50 = 1.00) and reaches the top 5
for two of seven. That gap is a ranking problem, not a retrieval one.

## Why this corpus is hard

- **Questions and regulations use different words.** "Who makes sure the bank follows the
  rules?" shares almost nothing with "The Board shall ensure that the bank has an
  appropriate Compliance Policy in place."
- **Exact references matter.** Section 35A and Section 45-L are different statutes whose
  embeddings score 0.794 against each other — higher than a correct semantic match at
  0.622. That measurement is why BM25 is in the pipeline.
- **The answer is often in a table.** 266 table chunks, and flattening a table into text
  detaches every value from its column.
- **The same rule exists per entity type.** The Kisan Credit Card Directions have four
  near-identical versions for Commercial, Small Finance, Regional Rural and Rural
  Co-operative Banks. Returning the wrong one is a wrong answer, and eight eval questions
  test exactly that.

## How it works

```
30 PDFs
  │  PyMuPDF for prose, pdfplumber for tables, interleaved in reading order
  │  headers, page numbers and contents pages removed
  ▼
13,321 records ──► recursive chunking, 1,000 chars / 150 overlap ──► 1,587 chunks
  │                tables split by rows with the header repeated
  │                each chunk carries title, chapter, section, page, page_end
  ▼
bge-small-en-v1.5 (384d, local) ─┐
                                 ├─► union, deduped ─► cross-encoder ─► top 5
BM25 (hyphen-aware tokenizer) ───┘                     ms-marco-MiniLM-L-6-v2
  ▼
GPT OSS 120B on Groq ──► JSON validated by Pydantic ──► quotes verified ──► answer
```

| Stage | Status | Notes |
| --- | --- | --- |
| Parse | Done | 30 PDFs, 624 pages, 238 tables extracted as Markdown |
| Chunk | Done | 1,587 chunks, none over the model's 512-token window |
| Embed | Done | Local, free, so re-indexing during experiments costs nothing |
| Retrieve | Done | Dense top 50 + BM25 top 20, unioned, cross-encoder reranked |
| Generate | Done | Structured JSON, citations by passage index, quotes verified |
| Evaluate | Done | 50 questions, 7 categories, recall@k and MRR per category |
| Postgres + pgvector | Not built | Deliberate: 1,587 vectors search in milliseconds in numpy, and a database would not have changed a single metric. See DECISIONS.md. |

## The evaluation

The eval set is the part of this project worth reading.

**Questions are written in a user's words first, then matched to the passage that answers
them** — never written from a passage, which produces questions that mirror their source
and measure vocabulary overlap rather than retrieval.

**Spread across seven failure modes** rather than fifty variations of one: vocabulary,
identifier, entity, numeric, table, spanning, and unanswerable. Each isolates a different
way the system can fail.

**Ground truth is (filename, page, optional substring)**, not a chunk index, so it survives
re-chunking while still distinguishing chunks that share a page.

Two measurement defects were found and corrected during the build, both of which had been
inflating the reported numbers and hiding the same component:

1. **Page-level ground truth counted neighbouring chunks as hits.** 54 of ~60 answer
   locations had several chunks on the page. Pinning 22 of them with a required substring
   dropped the headline recall@5 from 0.71 to 0.60 and revealed that only one table
   question in seven was returning its table.
2. **Rank fusion weighted 3:1 toward dense excluded BM25 by construction.** A dense chunk
   at rank 50 scores 3/110 = 0.0273; a BM25 chunk at rank 1 scores 1/61 = 0.0164. BM25-only
   candidates could never enter the fused pool, which is why hybrid and dense gave
   identical reranked results. Replacing fusion with a plain union recovered four points of
   recall@5.

BM25 was removed on the strength of the first measurement and restored once both were
fixed. `evals/results-*.json` holds the per-question ranks for every configuration tried.

## Known limitations

- **Citation verification is not faithfulness checking.** A quote is confirmed to be real
  text from the cited passage; nothing confirms it *supports* the claim. A measured case
  exists in DECISIONS.md.
- **~32 answer locations remain coarse.** Reported recall is still slightly optimistic.
- **Three questions are unreachable at depth 50**, all needing the query rewritten rather
  than the index improved — "interest benefit" has to become "interest subvention" before
  anything matches.
- **Tables reach the top 5 for two of seven table questions.** Found but badly ranked.
- **No persistence layer.** Chunks and embeddings are files; the API loads them at startup.

## Running it

```bash
python3 -m pip install -r requirements.txt
cp .env.example .env        # add your GROQ_API_KEY
```

Ingestion, in order:

```bash
python -m ingest.parse         # data/raw/*.pdf  -> data/parsed.jsonl
python -m ingest.chunk         # parsed.jsonl    -> data/chunks.jsonl
python -m ingest.embed         # chunks.jsonl    -> data/embeddings.npy
```

Evaluation and the API:

```bash
python -m evals.check_golden   # validate the golden set against the chunks
python -m evals.harness        # recall@k and MRR per category
uvicorn app.api:app --reload   # http://127.0.0.1:8000/docs
```

Source PDFs are committed, generated files are not, so the pipeline reproduces from a
clean clone.

## Design decisions

[DECISIONS.md](DECISIONS.md) records 20 decisions with the alternatives rejected, the
measurements behind each, and the trigger that would make it worth revisiting — including
the two reversals above.
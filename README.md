# Compliance Copilot

A retrieval system over Indian banking regulation. Ask a question in plain English,
get an answer grounded in RBI Master Directions with a citation to the document, the
clause and the page.

Built to work through production RAG patterns end to end: document parsing, chunking,
hybrid retrieval, reranking, grounded generation and retrieval evaluation. Design
decisions and the alternatives rejected are recorded in [DECISIONS.md](DECISIONS.md).

**Status: in progress.** The ingestion half works; retrieval is being built.

## Why this is harder than it looks

Regulatory PDFs break the naive pipeline in specific ways:

- **Questions and regulations use different words.** "Who makes sure the bank follows
  the rules?" shares almost nothing with "The Board shall ensure that the bank has an
  appropriate Compliance Policy in place."
- **Exact references matter.** Section 35A and Section 45-L are different statutes but
  nearly identical as text, so semantic search alone confuses them.
- **The answer is often in a table.** 238 of them here, and flattening a table into text
  detaches every value from its column.
- **The same rule exists per entity type.** The Kisan Credit Card Directions have four
  near-identical versions, one each for Commercial Banks, Small Finance Banks, Regional
  Rural Banks and Rural Co-operative Banks. Returning the wrong one is a wrong answer.

## Corpus

30 RBI Master Directions, December 2026, covering commercial banks, regional rural
banks, all India financial institutions, credit information companies, payment systems,
financial markets and foreign exchange. Each document's title, category and last-updated
date are tracked in `data/manifest.csv`.

Scale: 624 pages, 13,083 text blocks, 238 tables, 1,587 chunks.

## Pipeline

| Stage | Status | What it does |
| --- | --- | --- |
| Parse | Done | PyMuPDF for prose, pdfplumber for tables, interleaved in reading order; headers, page numbers and contents pages removed |
| Chunk | Done | Recursive splitting on clause boundaries, 1,000 characters with 150 overlap; tables split by rows with the header repeated |
| Embed | Next | bge-small-en-v1.5, 384 dimensions, running locally |
| Store | Planned | Postgres with pgvector, HNSW index |
| Retrieve | Planned | Dense plus BM25, fused with reciprocal rank fusion, then cross-encoder reranking |
| Generate | Planned | Structured JSON answers with citations, validated by Pydantic |
| Evaluate | Planned | Golden set of 50 questions; recall@k, MRR and faithfulness per configuration |

## Running the ingestion

```bash
python3 -m pip install pymupdf pdfplumber

python ingest/compare_parsers.py   # PyMuPDF vs pdfplumber on 5 PDFs
python ingest/parse.py             # data/raw/*.pdf -> data/parsed.jsonl
python ingest/checked_parsed.py    # per-file check: text kept vs raw text
python ingest/chunk.py             # parsed.jsonl -> data/chunks.jsonl
```

`data/parsed.jsonl` and `data/chunks.jsonl` are generated and not committed. The source
PDFs are, so the pipeline is reproducible from a clean clone.

Each chunk carries `filename`, `title`, `category`, `last_updated`, `type`
(text or table), `page` and `page_end`, which is what makes a citation possible.

## Checks that run today

- Every PDF in `data/raw/` has a manifest row and every row has a file: 30 of 30.
- Text kept per file against raw extracted text: 81-102 percent for most documents,
  67-76 percent for the four shortest, where the dropped contents page accounts for
  21-25 percent of the text.
- Chunk token lengths: median 194, maximum 375, none above the embedding model's
  512-token window.

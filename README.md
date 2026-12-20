# Compliance Copilot

Ask a question about Indian banking regulation in plain English, get an answer grounded
in RBI Master Directions with a citation you can open and check.

30 documents · 624 pages · 1,587 chunks · measured against a 50-question evaluation set.

## Example

```
POST /ask  {"question": "is poultry farming an allowed use of a Kisan Credit Card?"}
```

```json
{
  "answerable": true,
  "answer": "Yes. Poultry farming is permitted under the Kisan Credit Card as an allied
             activity under Animal Husbandry, which includes rearing of poultry birds.",
  "citations": [{
    "title": "RBI [Commercial Banks - Kisan Credit Card (KCC) Scheme] Directions, 2026",
    "page": 4,
    "quote": "Animal Husbandry | Rearing of dairy animals / poultry birds / ..."
  }],
  "unverified": []
}
```

The model cites passage *numbers*, never filenames, so it cannot name a document that
wasn't retrieved. Every quote is verified verbatim against its source; `unverified` lists
any that failed. Questions the corpus doesn't cover return `answerable: false`.

## How it works

```mermaid
flowchart TB
    subgraph ingest["Ingestion — offline, run once"]
        direction LR
        PDF["30 RBI PDFs<br/>624 pages"] --> PARSE["Parse<br/>PyMuPDF prose<br/>pdfplumber tables"]
        PARSE --> CHUNK["Chunk<br/>clause boundaries<br/>1,587 chunks"]
        CHUNK --> EMBED["Embed<br/>bge-small-en-v1.5<br/>384 dims, local"]
    end

    subgraph query["Query — per request"]
        direction LR
        Q["Question"] --> DENSE["Dense<br/>top 50"]
        Q --> BM["BM25<br/>top 20"]
        DENSE --> UNION["Union<br/>deduped"]
        BM --> UNION
        UNION --> RERANK["Cross-encoder<br/>rerank to top 5"]
        RERANK --> LLM["GPT OSS 120B<br/>via Groq"]
        LLM --> CHECK{"Quotes verbatim?"}
        CHECK -->|yes| OUT["Answer + citations"]
        CHECK -->|no, retry once| LLM
    end

    EMBED -.-> DENSE
    CHUNK -.-> BM
```

## Results

| Stage | recall@5 | recall@10 | recall@50 | MRR |
| --- | --- | --- | --- | --- |
| Dense only | 0.58 | 0.64 | 0.89 | 0.49 |
| + cross-encoder rerank | 0.60 | 0.73 | 0.89 | 0.55 |
| **+ BM25 union** | **0.64** | **0.78** | **0.93** | **0.57** |

Per question type: spanning 0.80, identifier 0.75, numeric 0.71, vocabulary 0.70,
entity 0.62, **tables 0.29** (recall@5). Tables are the weak point and the number is
reported rather than hidden — the right table is in the candidate pool for every table
question, it just doesn't reach the top 5.

## Evaluation

The eval set is the part worth reading. 50 questions across 7 failure modes — vocabulary
mismatch, exact statutory references, near-identical entity variants, tables, multi-chunk
answers, numeric thresholds, and out-of-corpus. Questions are written in a user's words
first and then matched to the passage that answers them, never written from a passage.

Ground truth is (filename, page, optional substring), so it survives re-chunking while
still distinguishing chunks that share a page.

Two defects were found in the evaluation itself during the build, both inflating the
reported numbers and hiding the same component. Correcting them dropped recall@5 from
0.71 to 0.60 and reversed an earlier decision to remove BM25. Both are written up in
[DECISIONS.md](DECISIONS.md).

## Known limitations

- Citation checks prove a quote is real, not that it supports the claim.
- Tables reach the top 5 for two of seven table questions.
- Three questions are unreachable at depth 50; all need the query rewritten, not the
  index improved.
- No persistence layer. 1,587 vectors search in milliseconds in numpy, so pgvector
  would not have moved a metric — cut deliberately, see DECISIONS.md.

## Running it

```bash
pip install -r requirements.txt
cp .env.example .env            # add GROQ_API_KEY

python -m ingest.parse          # data/raw/*.pdf -> parsed.jsonl
python -m ingest.chunk          # -> chunks.jsonl
python -m ingest.embed          # -> embeddings.npy

python -m evals.harness         # recall@k and MRR per category
uvicorn app.api:app --reload    # http://127.0.0.1:8000/docs
```

Source PDFs are committed, generated files are not, so it reproduces from a clean clone.

## Design decisions

[DECISIONS.md](DECISIONS.md) — 20 decisions with the alternatives rejected, the
measurements behind each, and the trigger that would make it worth revisiting.
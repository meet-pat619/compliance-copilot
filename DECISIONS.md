# Decisions

Design decisions for this project, each with the alternatives that were rejected
and the trigger that would make it worth revisiting. Newest at the bottom.

## Corpus: 30 RBI Master Directions, RBI only

Alternatives: add SEBI Master Circulars; include RBI circulars alongside Master
Directions; collect 60-100 documents instead of 30.

Master Directions are consolidated and current, so each one is the authoritative
statement on its subject; individual circulars are superseded over time and would
put contradictory text in the index. One regulator keeps the vocabulary and
document structure consistent, so parsing rules written for RBI layouts hold across
the whole corpus. 30 documents is enough to make retrieval non-trivial (several
near-identical texts, 238 tables, 1,587 chunks) without the parsing surface growing
for its own sake. Of 34 files downloaded, 3 were byte-identical duplicates and 1 was
the Weekly Statistical Supplement press release, which is two pages of figures and
would match numeric questions it cannot answer.

Revisit when: the eval set needs cross-regulator questions, or retrieval is already
strong enough that a harder corpus is the next useful test.

## Near-duplicate documents kept deliberately

The Kisan Credit Card Directions exist in four versions (Commercial Banks, Small
Finance Banks, Regional Rural Banks, Rural Co-operative Banks) with nearly identical
text, and the Miscellaneous Supervisory Directions and Cybersecurity Framework
likewise repeat across entity types.

These were kept rather than deduplicated because they are the hardest retrieval case
in the corpus: a question about one entity type must not return another's version.
Any retrieval configuration that cannot separate them is not working, and the golden
eval set will include questions that depend on exactly this.

Revisit when: never, unless they prove to dominate the eval set and hide other
failure modes.

## Manifest as a hand-built CSV, source_url left blank

Alternatives: derive metadata from the PDF text at query time; scrape RBI's listing
pages for URLs.

RBI filenames are random hash strings, so a citation needs a human-readable title and
date from somewhere; the manifest supplies them, and `category` doubles as a filter at
query time (restrict a search to Commercial Banks). Titles and "updated as on" dates
were read from each PDF's first page, taking the latest date where several are listed.
`source_url` is blank because a PDF records nothing about where it was downloaded from
and RBI reorganises its links; citations work from title, date and page without it.

Revisit when: citations need to be clickable. The fix is a scripted download that
records each URL as it fetches, not a later scrape.

## Parsing: PyMuPDF for prose, pdfplumber for tables

Alternatives: either tool alone; a commercial document-parsing API.

Compared on five PDFs chosen for variety (table-heavy, statistics-heavy, pure prose,
short). PyMuPDF runs at about 0.1s per file against pdfplumber's 1-2.4s, roughly 15x
faster, with cleaner reading order. Only pdfplumber detects tables and returns them as
rows: 42 in the FEMA deposits PDF. Using one tool for both means either flattened tables
(PyMuPDF) or slow, noisier prose (pdfplumber), so each is used for what it is good at.

Revisit when: a document arrives as a scan rather than digital text. Neither tool does
OCR, and both silently return almost nothing rather than failing loudly.

## Header and footer removal by frequency, not by hard-coded strings

Alternatives: hard-code each document's running header; strip by position (top and
bottom N points of the page).

A line appearing on at least half of a document's pages is treated as a header or
footer, plus a regex for bare page numbers and for the Devanagari letterhead, which
extracts as garbled characters. In the compliance-function PDF this found exactly one
line, the running title. Hard-coding means 30 rules that break on the 31st document;
stripping by position cuts real content from documents whose body text starts high on
the page.

Revisit when: a document carries its header on only the first few pages, which falls
below the 50 percent threshold and survives into the chunks.

## Table detection filtered to at least 2 rows and 2 columns

pdfplumber over-detects: it reported 43 tables in the 32-page non-bank PSO cyber
resilience PDF, 42 in the FEMA deposits PDF and 39 in the Commercial Banks KCC PDF.
After the filter: 8, 17 and 34. The rejected ones are bordered headings and indented
lists, which would otherwise become chunks of meaningless fragments in the index.

Revisit when: a real single-row table matters, or a proper false-positive count is
needed. The current filter was checked by eye on the highest-count files, not measured
against a labelled sample.

## Tables stored as Markdown, and their text removed from the prose

Alternatives: keep tables as flattened text; store them as JSON rows.

As Markdown, each value stays under its column header, so a model reading the chunk can
tell that "Animal Husbandry" is an allied activity and not a purpose. Flattened text
loses that: the same row extracts as "(ii) Fisheries & Rearing and capturing of fish"
with the activity and purpose interleaved. Markdown is chosen over JSON because LLMs
read Markdown tables reliably and it costs fewer tokens. The table's text is then cut out
of the page prose so each fact is stored once and retrieval cannot return the same row
twice, once as a fragment and once as a table.

Revisit when: a table needs to be queried numerically rather than read, which would call
for structured rows in their own store.

## Page content sorted by vertical position

Text blocks and tables are interleaved in reading order using each block's vertical
position on the page, rather than appending all tables after all prose.

Without it, a table is cut out of the prose and appended elsewhere, so the page reads
"...an indicative list of which is provided in the table below:" followed immediately by
the next clause, and the table it refers to sits out of context. Keeping reading order
means the chunker can place a table with the sentence that introduces it.

Revisit when: a document uses multi-column layout, where vertical position alone puts
the right-hand column's text between lines of the left.

## Table-of-contents pages dropped at 5 or more dot-leader lines

A page with five or more lines containing a run of five or more dots is treated as a
contents page and skipped: 1 page in most documents, 3 in the 50-page cybersecurity
ones.

A contents page is dense with chapter names and contains no rules, so for any question
naming a chapter it outranks the chapter itself. The cost was measured: in the four
shortest documents the dropped page is 21-25 percent of the text, which is why those
files keep only 67-76 percent of their raw characters while the rest keep 81-102 percent.
The per-file kept-text check confirmed the drop hits only contents pages.

Revisit when: a document uses dot leaders inside its body, which would lose a real page.

## Chunking: recursive, 1,000 characters with 150 overlap

Alternatives: fixed-size chunks; one chunk per section heading; semantic chunking.

Measured both on this corpus. Fixed-size cuts blindly: 73 percent of its chunks opened on
a lowercase fragment ("nd expeditiously" is the word "and" sliced in half) and 92 percent
ended without closing punctuation. Recursive splits on clause boundaries first, then
sentences, then words, which suits RBI Directions because they are already numbered
clauses (`6.`, `(a)`, `Chapter II`) that `join_lines` marks with a blank line. The result
is 1,587 chunks against 1,459, with a smaller median (776 against 1,000 characters,
because cutting on a boundary means stopping early), lowercase starts down to 9 percent
and unpunctuated endings down to 19 percent. Heading-based chunking was rejected because
section lengths in this corpus range from roughly 50 to 5,000 characters. Semantic
chunking costs an embedding call per sentence to rediscover boundaries these documents
state explicitly.

Two refinements: overlap is applied only when the previous chunk was cut inside a clause,
so a chunk that ended cleanly does not duplicate text; and a trailing heading is carried
into the next chunk rather than left stranded at the end of the previous one.

Revisit when: the eval harness runs. Chunk size and overlap are parameters to tune against
recall@k and MRR, not settings to declare final. The boundary percentages above are proxies
for quality, not measurements of it.

## Oversized tables split by rows, with the header repeated

A Markdown table over 1,500 characters is split between rows, and every piece repeats the
header row.

`bge-small-en-v1.5` reads about 512 tokens and silently ignores the rest, so the largest
table (3,519 characters, roughly 900 tokens) would have had about 40 percent of its rows
invisible to search with no error raised. Splitting mid-row would strand cells with no
column names, hence the repeated header.

Counted with the model's own tokenizer (`count_tokens.py`), the 1,521 chunks have a median
of 198 tokens and a maximum of 664, and 14 still exceed the limit. All 14 are tables. This
entry used to say none did, because it estimated 4 characters per token, and codes and
numbers use more. The ends of those 14 tables are missing from their vectors, but the LLM
still sees the full text if the chunk is retrieved. Not fixed yet: the fix is to split
tables by token count instead of characters. The effect on retrieval is not measured.

Revisit when: a table's header itself is multi-row, which this splitter treats as a single
header line plus a first data row.

## Embeddings: bge-small-en-v1.5, running locally

Alternatives: bge-base-en-v1.5 (768 dimensions), OpenAI text-embedding-3-small (1536
dimensions, API).

Chosen because the eval stage needs cheap re-indexing. Four retrieval configurations
(dense, BM25, hybrid, hybrid plus reranking) get compared against the golden set, and
tuning chunk size or the query prefix means re-embedding all 1,587 chunks each time. Local
and free means those experiments actually get run; a per-call cost means hesitating before
each one, which produces worse tuning. Local also means the repository clones and runs with
no API key for ingestion, and 384 dimensions keeps the pgvector index small and HNSW lookups
fast.

Trade-off accepted: bge-small scores a few points below bge-base on MTEB retrieval
benchmarks. The cross-encoder reranker should recover most of that, and the eval harness
will show whether it does.

Revisit when: recall@10 plateaus below target and the reranker does not close the gap. Try
bge-base before reaching for an API model.

## Chunk context prepended before embedding, kept separate from the body

Alternatives: prepend it to the chunk text itself; embed the bare body.

Each chunk carries `embed_text` (title, chapter, section, and for tables the page and
column names, then the body) alongside `text`, which stays clean for display and
citation. Keeping them separate makes the prefix switchable for experiments, and keeps
the boundary metrics measuring the body rather than the prefix.

Mixed result when measured on three queries. Tables appeared in results for the first
time, because the table prefix adds information that varies per chunk. The title prefix
changed no ranking: it is identical across every chunk of a document, so it cannot
separate two chunks within one. Statutory-reference queries got worse, from four of five
correct hits down to one, because the title is itself statutory-sounding boilerplate.

Heading state was initially reset per segment and so was lost after every table: only 36
percent of chunks carried a chapter. Carrying it across segments raised that to 56
percent and gave tables their chapter and section too.

Resolved by the baseline run. Entity questions score recall@5 of 1.00 and MRR 0.69, and
every entity question's answer document carries the institution type in its title, which
sits in the prefix. The title is doing the cross-document disambiguation. The earlier
conclusion that the prefix was a no-op came from three queries that all needed
within-document discrimination, where it genuinely does nothing. Keep the title.

Revisit when: an experiment indexing bare `text` rather than `embed_text` shows the
prefix costing more elsewhere than it earns on entity questions.

## Evaluation: a 50-question golden set, ground truth by (filename, page)

Alternatives: judge retrieval by reading results; LLM-as-judge; a public benchmark.

Built because inspection failed twice in a row. One change degraded statutory-reference
queries from four of five hits to one and was caught by accident; the next was
mechanically correct and changed nothing at all. A regression in a query nobody is
watching is invisible by definition.

Ground truth is (filename, page), not a chunk index, so the set survives re-chunking,
and chunk size and overlap are still to be tuned. A hit counts when a retrieved chunk's
filename matches and its page..page_end range covers the answer page.
`evals/check_golden.py` verifies every referenced file and page exists.

Questions are written in a user's words and then matched to the passage that answers
them, never written from a passage, which would mirror its vocabulary and measure
lexical overlap instead of retrieval.

Fifty questions across seven failure modes, not fifty of one kind: vocabulary 10,
identifier 8, entity 8, numeric 7, table 7, spanning 5, unanswerable 5. Entity questions
name an institution type and count the three sibling documents as misses. One spanning
question covers the KCC purpose list severed by its own table, a case known to fail
today, kept as a regression test. Unanswerable questions carry an empty answers list,
are excluded from recall and MRR, and test refusal at the generation stage. Known flaw, found by the baseline: the identifier questions are phrased as "under which
law is X issued", which a document's preamble answers almost verbatim. They score 0.75
recall@5 and 0.75 MRR, but they are not testing what the category claims. The failure
that motivated the category was a bare lookup, "Section 35A of the Banking Regulation
Act", with no document named and no question structure. Bare-reference questions need
adding before this row means anything.

Revisit when: a failure mode appears that no category covers, or a category saturates at
100 percent and stops discriminating between configurations.

## Eval harness: recall@k and MRR, per category, retrievers as callables

Alternatives: a single aggregate score; precision@k; an LLM grading answers.

Both metrics, because they answer different questions. recall@k says whether a correct
passage reached the top k at all, which is what gates the generation stage. MRR says how
high it landed, which is what a reranker moves. A system that finds the answer at rank 5
every time scores recall@5 of 1.00 and MRR of 0.20; one that finds it at rank 1 half the
time scores 0.50 and 0.50. Precision@k was rejected because most questions here have one
or two correct passages, so precision is capped by k and mostly measures k.

Reported per category, never as one number. The final aggregate of 0.64 recall@5
decomposes into identifier at 0.75 and table at 0.29, which point at opposite work.

A retriever is any function (query, k) -> ranked chunks, registered in a dict. Dense,
BM25, rank fusion and reranking are then a few lines each and the comparison table comes
free. Hardcoding numpy into the harness would mean rewriting it for every retrieval
change.

Per-question ranks are written to evals/results-<name>.json so a later run can be diffed
question by question rather than only compared on aggregates.

Revisit when: the generation stage exists. Faithfulness and citation accuracy are not
measurable by either of these.

## BM25: removed, then restored once the measurements were fixed

Alternatives: dense only; rank fusion as the final ranker.

BM25 scores a chunk on the query words it contains, weighted by inverse document
frequency, so a rare term dominates. "Poultry" appears in 4 of 1,587 chunks: BM25 ranks
the allied-activities table that contains it 1st of 1,587 with a score of 15.97, and the
four KCC variants' versions of that table take ranks 1 to 4. Dense retrieval does not
find it at depth 50.

It was removed and restored the same day. Two measurement defects had each
independently hidden its contribution.

First, page-level ground truth counted a neighbouring chunk on the same page as a hit, so
the poultry question scored rank 1 while the table was absent from the results entirely.

Second, rank fusion weighted 3:1 toward dense made BM25-only candidates mathematically
unable to enter the fused top 50: a dense chunk at rank 50 scores 3/(60+50) = 0.0273,
while a BM25 chunk at rank 1 scores 1/(60+1) = 0.0164. The fused pool was dense's pool,
which is why reranking it produced byte-identical metrics.

Rank fusion was then dropped entirely rather than retuned. A reranker does its own
ordering, so the generator's only job is coverage: dense top 50 and BM25 top 20 are
unioned and deduped, and the cross-encoder scores all of them.

Measured against reranking the dense pool alone: recall@5 0.60 to 0.64, recall@10 0.73 to
0.78, recall@50 0.89 to 0.93, MRR 0.55 to 0.57. Four of six categories are identical to
the decimal; the entire gain is in tables (recall@50 0.86 to 1.00, recall@5 0.14 to 0.29)
and vocabulary (recall@50 0.80 to 0.90, recall@5 0.60 to 0.70). The vocabulary gain was
not predicted — the reasoning had been that BM25 cannot help where the query shares no
rare term with the answer, and it rescued the DICGC deposit-insurance question anyway.

Revisit when: nothing pending. This is the shipped configuration.

## Reranking: cross-encoder over the top 50, ms-marco-MiniLM-L-6-v2

Alternatives: no reranker; BAAI/bge-reranker-base; reranking a shallower pool.

A bi-encoder embeds query and passage independently, so passage vectors precompute and
search is one matrix multiply, but the comparison never sees the specific query. A
cross-encoder processes the pair jointly and is far more accurate, at one forward pass
per pair, which rules it out across 1,587 chunks. Hence two stages.

Depth 50 returning 5, because reranking a top 5 reorders the set without changing it and
cannot improve recall. The reranker's job is reaching deep and pulling up: the dense pool
at depth 50 holds a correct passage for 0.89 of questions against 0.58 in the top 5.

Measured against dense on the corrected ground truth: MRR 0.49 to 0.55, recall@10 0.64 to
0.73, recall@5 0.58 to 0.60. The MRR gains land where the answer was found but badly
ranked — spanning +0.26, numeric +0.20, table +0.03. Vocabulary lost 0.06, the only
regression, which fits a model trained on web search queries meeting formal legal
register.

bge-reranker-base was tried on the expectation that a bge reranker would pair with bge
embeddings and suit the domain. It scored 0.76 recall@10 and 0.60 MRR against MiniLM's
0.82 and 0.64, while being roughly 3x slower and 1 GB larger. Kept the smaller model.
Those figures predate the ground-truth correction and were not re-measured, but the gap 
was wide.

Revisit when: a reranker trained on legal or regulatory text is available, or query
expansion closes the vocabulary gap that this one widens.

## Ground truth pinned with an optional "contains" substring

Alternatives: keep page-level ground truth; switch to chunk ids.

Page-level ground truth counted any chunk from the right page as a hit, and 54 of roughly
60 answer locations had more than one chunk covering the page. Reported recall was an
upper bound by an unknown margin.

Chunk ids were rejected because chunk size and splitting are tunable parameters, and
index-based labels would be invalidated by every re-chunk. Instead an answer may carry an
optional `contains` string, and a hit additionally requires that substring to appear in
the matching chunk. It survives re-chunking while distinguishing chunks that share a page.

Applied to 22 locations across 19 questions: the table questions, and specific-clause
questions where a single number or phrase is the answer. The remaining locations are left
unpinned because several chunks on those pages are legitimately relevant.

Effect: reranked dense fell from 0.71/0.82/0.96/0.64 to 0.60/0.73/0.89/0.55
(recall@5/@10/@50/MRR). Tables fell hardest, recall@5 from 0.43 to 0.14, because a table's
page almost always holds prose chunks too. Identifier, spanning and vocabulary were
unchanged to the decimal, since none of their answers were pinned — a useful check that
the change did only what it was meant to.

Revisit when: a category saturates and the unpinned locations start hiding movement.

## Generation: answers cite passage numbers, with verbatim quote checks

Alternatives: free prose with sources listed afterwards; letting the model write
filenames; relying on a provider's native JSON mode.

Passages are presented as numbered items and the schema accepts an integer, so a citation
can only point at something actually retrieved. Allowing the model to write a filename
would let it name a document that was never in context; with indices that class of
hallucination is impossible by construction, and the index is resolved to a real document
and page afterwards.

Every citation also carries a quote, checked as a whitespace-normalised substring of the
passage it names. This is the step that turns "trust the model" into "verify the model",
and fabricated evidence fails before the answer is returned.

Pydantic validates the shape and a failure is retried once with the specific problem named.
Validation was chosen over a provider's JSON mode so the pipeline runs against any
OpenAI-compatible endpoint; the provider feature is then an optimisation, not a dependency.
Plus temperature 0, and an `answerable` flag so the model declines rather than answering
from the nearest irrelevant passage, which is what the five unanswerable golden questions
test.

Model: GPT OSS 120B on Groq. Chosen on throughput, not price — a generation pass over the
golden set costs around two cents on a small paid model, so cost was never the constraint,
but Groq returns in well under a second, which decides whether prompt iteration happens at
all. OpenAI-compatible, so only the base URL differs.

Known limitation, measured: quote verification proves a quote is real, not that it supports
the claim. Asked whether poultry farming qualifies under the KCC scheme, the model cited
"(8) Investment requirements for agriculture and allied activities" — verbatim, right page,
and not evidence for poultry. Adding a rule to cite the most specific passage rather than a
general clause stopped the inference, and the model then refused, which was correct because
retrieval had not supplied the table.

Revisit when: faithfulness scoring exists. Citation verification cannot cover this and no
amount of prompt work will.

## Retrieval lives in app/, not in the eval harness

Alternatives: leave it in evals/harness.py and import it with a sys.path insertion.

`load`, `make_dense` and `make_reranker` were written inside the harness because the
harness came first. That left the application importing its core from the test folder
through a runtime path insertion that static analysis cannot resolve, and FastAPI would
have had to repeat the trick.

Retrieval is the product; the harness is one consumer of it. `app/retrieval.py` now holds
data loading, the retrievers, and a `build_search()` that assembles the shipped
configuration in one call. `evals/harness.py` keeps scoring and reporting only. Paths
resolve from a ROOT derived from the module's own location rather than the working
directory, so scripts behave the same wherever they are run from, and both entry points
run as `python -m`.

Revisit when: nothing pending.

## HTTP API: FastAPI, models loaded once, blocking handlers in a threadpool

Alternatives: a CLI only; async handlers; loading models inside the request.

Two endpoints, serving different jobs. `/search` returns ranked passages with no LLM
call — fast, free, and the surface used to tell a retrieval failure from a generation
failure. `/ask` runs the full pipeline and returns the answer, citations resolved to
document and page, and the list of citations that failed verification.

Exposing those failures in the response was deliberate. A caller can see whether the
evidence checked out rather than assuming it; an empty `unverified` list is a claim the
API is making about itself.

Models load in the `lifespan` handler and live in module state. Constructing a
SentenceTransformer, a CrossEncoder and a BM25 index inside the request handler would add
roughly fifteen seconds to every call.

Handlers are plain `def`, not `async def`. Retrieval and reranking are CPU-bound and block
for a second or more, and a blocking call inside an async handler stalls the event loop and
serialises every other request. FastAPI runs a `def` handler in a threadpool instead.

Measured: 2,457 ms end to end for a reranked, generated, verified answer. Most of it is
70 cross-encoder forward passes on CPU plus the Groq round trip; `/search` alone is a
fraction of that.

Revisit when: concurrency matters. The threadpool is bounded and the cross-encoder is the
bottleneck, so batching or a GPU would be the first moves.

## Cap the heading carry in the chunker

The "never leave a heading dangling" rule treats any short piece without closing
punctuation as a heading. Lists of old circulars ("33. FMRD.DIRD.06/... dated March
20, 2015") end in a year, so every line qualified: the rule carried ~900 characters
forward 73 times and emitted 66 one-line chunks. At the word level it is worse: a
2,600-character run with no full stop became 278 chunks of ~7 characters.

Capped the carry at 200 characters. Real headings and clause numbers carry under
200, so they still move. 1,587 chunks → 1,521, all 66 removed from one file. No
golden answer chunk changed.

Result: no question's rank changed in any configuration. recall@5 0.64, recall@10
0.78, recall@50 0.93, MRR 0.57, as before. A correctness fix, not a performance one:
the fragments never outranked a correct answer on this golden set.
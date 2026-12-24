# local-rag — plan

Last updated: 2026-12-24

This is the full plan: what exists, what the problem is, every option that was
researched, what each one costs on the target machine, what was decided and
why, and the order to build it in. Nothing here is implemented yet beyond the
imported Simple-RAG codebase (layer 1).

This version integrates the repository review added in commit `3143513`
("Enhance Simple-RAG with architecture and implementation advice") into the
sections it belongs to — current code, prerequisite fixes, target design,
build order, open questions — instead of appending it at the end. No review
content was removed; where it disagrees with the rest of the plan (module
names, observed models, `top_k`), both versions are kept and flagged.

## Status

- Repository: public, MIT-licensed.
- The Simple-RAG codebase has been imported as the starting point
  (see "Current code" below). `uv.lock` was not imported.
- A protective `.gitignore` is in place: personal corpus files, the Chroma
  index, exports, `.env`/local config, and model files are blocked from
  accidental commits.
- **Privacy rule:** this repo is public and the project runs on personal
  data. Never commit the corpus or anything derived from it that contains
  personal text: index files (`chroma_db/`), cluster cards with
  representative chunks, LLM summaries, entity databases, exports. Code and
  plans only, unless a derived file has been checked first.
- No global-question layer is implemented yet.
- 2026-12-24: the latest Simple-RAG changes were synced here (commit
  `a1853d9`): central configuration (`config.py`), document extraction
  (`extraction.py`), and citation-aware retrieval. That completes fixes
  A–D below; fix E (configurable directory-filter rules) remains open.
  Both READMEs were updated to match (local-rag `b5366e8`, Simple-RAG
  `8aa247a`).

## Problem

Plain top-k vector RAG answers specific questions well, but global questions
("what is in my dataset?", "what are the main themes?") fail. This is a
fundamental limitation of plain RAG, not a bug in this implementation:

- The model only ever sees the chunks most similar to the question.
- That works for specific questions, because the answer lives in a few chunks.
- No retrieved chunk describes the whole corpus, so global answers are
  inferred from biased local fragments.
- Increasing top-k adds more fragments; it does not create a global view,
  and on a CPU it also makes every query slower.

The fix is to precompute some kind of global view at index time (statistics,
cluster cards, summaries, entities) and route each question to the view that
matches it, instead of showing the model raw chunks for everything.

## Constraints

- Machine: Surface Pro 7, Intel i5-1035G4 (4 cores), 8 GB RAM, CPU-only.
  (Cost estimates made earlier for a much stronger ASUS/RTX 5070 machine do
  not apply here; that is not the machine this runs on.)
- Corpus: roughly 34–44 MB of personal text files.
- Chunking: 1,200 characters, 150 overlap (`indexer.py`), so each step
  advances 1,050 characters. 44 MB therefore yields roughly
  41,900–44,000 chunks. The similarity between "44 MB" and "~44k chunks" is
  a coincidence caused by one chunk step being roughly 1 KB. Actual Chroma
  chunk count still to confirm.
- Embedding the corpus took about 1 hour (roughly 12 KB/s; the ~20 KB/s
  observed during processing is the same ballpark and most likely reflects
  embedding throughput, not LLM generation speed).
- **Both indexing cost and query cost matter.** Heavy precomputation is not
  free; an earlier "precompute everything overnight" version of this plan
  was scrapped for exactly that reason. The design must balance indexing
  time on the Surface against cheap queries.
- Query target: rule-based routing plus **one** LLM answer call with a
  capped context (~2–4k tokens), because CPU prefill/generation dominates
  latency. Local chat models here should be planned around a small class
  (roughly 3–4B Q4 as a practical ceiling on 8 GB; estimate, not measured).
- Indexing budget still to choose: ~30 minutes, ~1 hour, or
  overnight/resumable. Several decisions below depend on it.

## Current code (imported from Simple-RAG)

| File | Role |
| --- | --- |
| `config.py` | Central configuration: loads `config.toml` (scan dirs, models, database, indexing, RAG limits, extraction) — fix D, done |
| `extraction.py` | Format-specific text extraction: text, HTML, XML, PDF, DOCX, ODT, RTF, plus allowlisted SQLite (disabled by default) — fix A, done |
| `dataset.py` | Discovers and filters personal files (cache/toolchain/hidden/log filtering), loads contents via `extraction.py` |
| `indexer.py` | Chunks files (1,200/150), embeds via Ollama `all-minilm`, incremental upserts into Chroma with stable chunk IDs (hash of path, file hash, embedding model, chunk size, overlap, chunk index); metadata carries filename, path, file hash, chunk index |
| `database.py` | Chroma persistent client, `chroma_db/`, collection `computer_files_minilm`, cosine distance |
| `build_database.py` | Entry point: discover files, index them |
| `main.py` | Chatbot: embeds the question, retrieves top chunks, answers |
| `export.py` | Copies the selected dataset out without touching the database |
| `tests/` | Tests for dataset filters, indexer, export, build_database, plus a concurrency benchmark |
| `config.example.toml`, `pyproject.toml`, `requirements.txt`, `setup.sh` | Configuration and setup |

### What the imported code already gives us (repository review)

My main recommendation is to build local-rag on top of Simple-RAG, not start another RAG implementation. You already have most of the expensive foundation: file discovery, filtering, chunking, Ollama embeddings, persistent ChromaDB storage, incremental indexing and basic question answering.

The proposed architecture is a sensible next step. It addresses a real limitation in the existing implementation: your current system retrieves a handful of relevant chunks, but has no representation of the dataset as a whole.

I inspected the default main branch of both repositories, including the implementation files, configuration, dependency definitions, tests and planning document.
Reuse existing foundation
Add new retrieval layers

| Capability | Current implementation | Assessment |
| --- | --- | --- |
| File discovery | dataset.py | Keep |
| File filtering | dataset.py | Keep, refine |
| Chunking | indexer.py | Keep initially |
| Embeddings | Ollama all-minilm | Reuse |
| Vector storage | Persistent ChromaDB | Keep |
| Incremental indexing | Stable IDs and file hashes | Keep |
| Basic retrieval | main.py, `top_k` from config (example: 5) | Improved (fix C/D) |
| LLM answering | Ollama, Llama 3.2 1B | Keep initially |
| Source citations | `[S1]`-style references in answers | Done (fix C) |
| Corpus statistics | Scan report only | Add |
| Global themes | Not implemented | Add |
| Entity relationships | Not implemented | Optional |
#### The most important thing: reuse your existing embeddings

Your current implementation uses:
- Chunk size: 1,200 characters.
- Overlap: 150 characters.
- Embedding model: all-minilm.
- Chroma collection: computer_files_minilm.
- Stored metadata: filename, absolute path, file hash and chunk index.
This is already compatible with the starting point in your local-rag plan.

You should not need to re-embed the existing corpus just to introduce corpus statistics, clustering or entity extraction.

The new cluster-building process can retrieve the existing embeddings from ChromaDB and work with them.

That potentially saves another hour of embedding time on your Surface.

This is layer 1 of the design below. Everything else is new. Proposed new
modules, following the existing flat layout: `stats.py` (layer 2),
`clusters.py` (layer 3), `entities.py` (layer 4), `summaries.py` (layer 5),
`router.py` (question classification + evidence merge, called from
`main.py`).

The repository review below proposes a slightly different split
(`statistics.py`, `cluster_builder.py` + `cluster_cards.py`, `extractors.py`,
`retrieval.py`, `answer.py`). Both name sets are kept in this plan; pick one
set before writing code (open question) so modules are not created twice
under two names.

## Fixes in the imported code before adding layers (A–D done, E open)

From the repository review added in commit `3143513`. These are about the
imported Simple-RAG code itself, and several of them (citations,
centralised configuration) are prerequisites for the layers below, not
optional clean-up.

There are a few issues worth resolving before adding the new architecture.
### A. Document extraction — ✅ done (synced 2026-12-24)

Implemented in Simple-RAG and synced here in commit `a1853d9`: `extraction.py` handles text, HTML, XML, PDF (`pypdf`), DOCX (`python-docx`), ODT (`odfpy`), RTF (`striprtf`), and explicitly configured, allowlisted SQLite (disabled by default), controlled by `extraction.enabled_formats` in `config.toml`, with `tests/test_extraction.py`. Short personal notes are retained (the old `MIN_FILE_BYTES = 256` concern). Original finding kept below for the record.


This is the most important one.

In dataset.py, PERSONAL_EXTENSIONS includes:
- .pdf
- .docx
- .odt
- .rtf
- .db, .sqlite, .sqlite3
However, is_readable() and load_file() attempt to read files as UTF-8 text.

PDF, DOCX, ODT and SQLite files are generally binary formats. They will typically be rejected by the existing readability checks or decoding step.

Consequently, the README gives a broader impression of document support than the implementation actually provides.

What I recommend:
| Format | Required implementation |
| --- | --- |
| TXT, MD | Existing UTF-8 loader |
| JSON, JSONL | Existing loader, optionally format-aware |
| Python, JS, TS, SQL | Existing loader |
| HTML, XML | Extract meaningful text, remove markup where appropriate |
| PDF | pypdf text extraction |
| DOCX | python-docx |
| ODT | odfpy |
| RTF | Add an RTF text extractor |
| SQLite | Separate, explicitly configured database extraction |
Do not necessarily support all these formats immediately. First determine which ones account for a meaningful proportion of your 34–44 MB corpus.

I would also reconsider MIN_FILE_BYTES = 256. A short personal note can be useful despite being smaller than 256 bytes.

Relevant code: dataset.py.
### B. The README doesn't match the actual code — ✅ done (2026-12-24)

Both READMEs were updated on 2026-12-24 (local-rag `b5366e8`, Simple-RAG `8aa247a`): correct entry points (`build_database.py` indexes, `main.py` answers), run commands, and test list. Original finding kept below.


There is a small but important documentation inconsistency.

The current implementation has two distinct entry points:
- build_database.py discovers files and indexes them.
- main.py performs question answering.
But the README describes main.py as the indexing entry point.

It also refers to tests/test_main.py, whereas the repository contains tests/test_build_database.py.

I would correct this before building more functionality.

Suggested commands:

```bash
# Index the dataset
uv run python build_database.py

# Ask questions
uv run python main.py

# Run tests
uv run python -m unittest discover -s tests
```


Relevant files: README.md, build_database.py, main.py.
### C. Retrieval throws away useful source information — ✅ done (synced 2026-12-24)

Retrieval now keeps chunk ID, text, filename, path, chunk index, and similarity, assigns `[S1]`-style source references, and asks the chat model to cite claims. Still to apply the same references to cluster-card representative chunks when layer 3 exists. Original finding kept below.


Your Chroma query already requests:
```python
include=["documents", "distances", "metadatas"]
```


But retrieve() only returns the document and similarity.

It discards the filename, original path and chunk index, even though these are available.

That prevents the answering model from reliably identifying its sources.

Change the retrieval result to retain:

```python
{    "chunk_id": chunk_id,    "text": document,    "filename": metadata["filename"],    "path": metadata["path"],    "chunk_index": metadata["chunk_index"],    "similarity": similarity,}
```


Then give every retrieved source a reference such as:

```text
[S1] Documents/project-a/notes.md, chunk 12
[S2] Documents/research/topic.md, chunk 4
```


Ask the model to cite its claims using [S1], [S2], etc.

This should be applied to both vector retrieval and representative chunks from your future cluster cards.
### D. Configuration is scattered — ✅ done (synced 2026-12-24)

`config.py` centralises `config.toml` (scan dirs, models, database, indexing, RAG limits, extraction); `config.example.toml` carries the values below, including `top_k = 5`. `database.py` is the single place opening ChromaDB (`main.py` and `indexer.py` import its collection). Original finding kept below.


Currently:
- indexer.py defines the embedding model and chunking.
- main.py independently defines the embedding and chat models.
- database.py defines the Chroma path and collection.
- dataset.py loads scan directories from TOML.
This creates an avoidable risk of indexing with one embedding model and querying with another.

Move these settings into a central configuration file.

For example:

```toml
[models]
embedding = "all-minilm"
chat = "hf.co/bartowski/Llama-3.2-1B-Instruct-GGUF:latest"

[database]
collection = "computer_files_minilm"
path = "./chroma_db"

[indexing]
chunk_size = 1200
chunk_overlap = 150
batch_size = 32

[rag]
top_k = 5
context_token_budget = 3000
max_answer_tokens = 512
```


These are initial configuration values, not measured optimal settings.

Also make database.py the single place responsible for opening ChromaDB. main.py currently constructs another client and collection rather than reusing the database module.
### E. Review the directory filters — still open

Not yet done: `docs`/`examples`/`vendor` are still excluded globally by name in `dataset.py`.

Your filtering is quite comprehensive, which is good.

However, excluding directory names such as docs, examples and vendor globally can also exclude legitimate personal material.

For example, a folder called Documents/Research/docs might contain exactly the information you want.

I would eventually move these exclusions into configurable path rules rather than relying exclusively on directory names.

Note on B: the README mismatch described there is in Simple-RAG's README.
This repo's README is the plan summary, so here the fix means: when this
README documents usage, use the correct entry points and test path above.

## Target design (hybrid router)

Layers, cheapest first. Each layer answers the question type it is good at;
a router picks the layer(s) per question.

| # | Layer | Answers | Indexing cost | Status |
| --- | --- | --- | --- | --- |
| 1 | Vector RAG (existing code) | Specific questions | Already paid (~1 h embedding) | Done |
| 2 | Corpus statistics & metadata | Inventory / count questions, exactly | Almost none | Planned |
| 3 | Extractive cluster cards (no LLM) | Global theme questions | Clustering existing embeddings only | Planned |
| 4 | spaCy entity layer | Entity inventory, relationship tracing | Measured cheap (see below) | Optional |
| 5 | Limited LLM cluster summaries | Smoother global answers | ~48–64 LLM calls, if benchmark fits budget | Conditional |

### Layer 1 — Vector RAG (existing)

Ollama embeddings + ChromaDB, as imported. Specific questions only. Keep as
the base layer; do not replace it.

### Layer 2 — Corpus statistics & metadata

File counts, folders, extensions, sizes, dates, stored in SQLite/JSON and
computed at index time from `dataset.py` discovery. Answers inventory/count
questions exactly ("how many files", "what kinds of files", "which folders
are biggest") with no LLM guessing. Almost no indexing cost, trivially
incremental. This alone fixes a whole class of global questions that no
summary or graph answers reliably.

### Layer 3 — Extractive cluster cards (no LLM)

Cluster the existing chunk embeddings into ~48–64 themes. Per cluster store:
keywords, entities (if layer 4 exists), file types, chunk/file counts, and a
few representative chunks (closest to the cluster centre). Global questions
retrieve cards, not raw chunks, so the model sees a map of the whole corpus
in a small context.

- No LLM writing at index time, so cards are factual, cheap, and cannot
  hallucinate.
- Reuses embeddings that already exist; clustering 42k small vectors is
  minutes of CPU, not hours.
- Cards are derived data containing personal text (representative chunks):
  keep them out of this public repo (see privacy rule).

### Layer 4 — spaCy entity layer (optional, measured cheap)

spaCy is a classical NLP library, not an LLM and not a vector/embedding
system: an LLM writes text, vector search finds passages by meaning, spaCy
labels text like a highlighter with grammar training (named-entity
recognition, part-of-speech, parsing). It never answers the user itself; it
produces structured labels that other code stores and searches.

Design: NER-only pipeline (`tok2vec + ner`, parser/tagger/lemmatizer/
attribute_ruler off) plus an EntityRuler for project names the stock model
will miss (CommandHub, VisionGraph, ESP32, …). Entities become nodes in
SQLite; entities appearing in the same chunk get a co-occurrence edge,
PMI-weighted so ubiquitous entities do not connect to everything. Tables:
entities, mentions (entity → chunk), edges (entity pair, weight). At query
time: find the question's entities, walk 1–2 hops, pull the source chunks,
and let the LLM answer from those chunks in the usual single call.

Strengths:

- Relationship tracing ("what connects X and Y") and exact entity inventory
  ("which projects/people/tools appear, and how often").
- Deterministic and debuggable; every answer traces back to source chunks.
- Cheap queries, and exact incremental updates by file hash.

Weaknesses, honestly:

- Edges mean "appeared together", not a labelled relationship. The LLM still
  has to read the chunks to say *how* two entities relate.
- Concepts that are not named entities are missed entirely.
- Aliases split into separate nodes without normalisation or a curated alias
  table.
- Portuguese or mixed-language data may underperform under the English model
  (`en_core_web_sm`); `pt_core_news_sm` exists if the corpus is mostly
  Portuguese. Corpus language mix is still unknown.
- Code and filenames can create junk entities that need filtering.

### Layer 5 — Limited LLM cluster summaries (conditional)

One short summary per cluster, written from its card + representative chunks:
~48–64 LLM calls total, not 42k. This is the affordable subset of
hierarchical/RAPTOR-style summarisation. Smoother global answers than raw
cards, at the price of indexing time and possible summary hallucination.

Add only if a measured benchmark (time one representative summary call,
extrapolate to 48/64 clusters) fits the chosen indexing budget. Earlier
estimates of 20–60 minutes were based on the wrong machine and do not apply
to the Surface.

### Router

Cheap rules classify each question, retrieve evidence from the matching
layer(s), merge and cap the context, then make one LLM answer call with
citations:

1. Classify: specific / global / count-inventory / relationship, by rules
   (question words, entity presence, explicit override).
2. Retrieve from the matching layer(s): chunks (1), statistics (2), cards
   or summaries (3/5), entity neighbourhood chunks (4).
3. Merge evidence, deduplicate, cap to ~2–4k tokens.
4. One LLM answer call, citing sources.
5. Ambiguous questions retrieve from two layers rather than guessing.
6. A manual override (force global mode) should exist, because rule-based
   classification will sometimes be wrong.

### What the upgraded system will give you

The biggest improvement is that you will have four different ways of accessing your information.
#### 1. Specific knowledge — Vector RAG (layer 1)

Existing functionality.

Example: "What did I write about the ESP32 display problem?"

Retrieves relevant original chunks and provides source citations.


#### 2. Exact inventory — SQLite statistics (layer 2)

New functionality.

Examples:
- How many files have I indexed?
- How much Markdown versus Python do I have?
- Which folders contain the most information?
- What is the oldest document?
- How many chunks belong to each project?
These should be answered directly from the database, not guessed by an LLM.


#### 3. Global understanding — Cluster cards (layer 3, summaries layer 5)

New functionality.

Examples:
- What are the main themes in my files?
- What do I spend most of my time researching?
- What are the main projects represented in my dataset?
- What subjects appear repeatedly?
- Give me an overview of my knowledge base.
Instead of asking Chroma for three similar chunks, the model receives a condensed representation of the entire dataset.


#### 4. Entity and relationship tracing — Optional spaCy (layer 4)

Examples:
- Which projects mention ESP32?
- Which technologies appear together?
- Where have I mentioned a particular library?
- Which documents mention the same people or projects?
This adds an entity index and co-occurrence information. Co-occurrence indicates association, not necessarily a real semantic relationship, so the original chunks must support the answer.



The important difference is that these layers complement one another. You are not replacing vector RAG with clustering.

### Recommended architecture

I would implement the following structure while retaining your existing code wherever possible.
#### Indexing pipeline

Personal files

Configured folders and supported file formats

Discovery and extraction

Existing dataset.py + format-specific extractors

Incremental indexing

Existing indexer.py + Ollama embeddings

ChromaDB

Original vectors, chunks and source metadata


SQLite

File manifest, statistics, cluster cards and optional entities



#### Question answering pipeline

User question

Rule-based router

Specific / global / count / relationship

Vector search

Relevant original chunks


SQLite statistics

Exact inventory answers


Cluster cards

Whole-dataset representation


Entity index

Optional relationship evidence



Evidence merger and context limiter

Deduplication, source references and token budget

One Ollama answer call

Grounded response with source citations


#### Suggested project structure

I would evolve the existing code into something like this:

```text
local-rag/
│
├── config.toml
│
├── dataset.py              # Existing, improved
├── extractors.py           # New document extraction
├── indexer.py              # Existing
├── database.py             # Existing, centralised
│
├── statistics.py           # New: corpus inventory
├── cluster_builder.py      # New: extractive clusters
├── cluster_cards.py        # New: card persistence/retrieval
├── entities.py             # Optional: spaCy
│
├── router.py               # New: question classification
├── retrieval.py            # New: retrieval coordination
├── answer.py               # New: answer generation and citations
│
├── build_database.py       # Indexing entry point
├── main.py                 # Question-answering entry point
│
├── data/
│   └── metadata.sqlite
│
├── tests/
│   ├── test_indexer.py
│   ├── test_statistics.py
│   ├── test_cluster_builder.py
│   ├── test_router.py
│   ├── test_retrieval.py
│   └── test_citations.py
│
└── chroma_db/
```


`data/metadata.sqlite` and `chroma_db/` in that structure are local-only:
the protective `.gitignore` already blocks `data/`, `*.sqlite` and
`chroma_db/`, and they must never be committed (privacy rule above).

## Measured numbers

- spaCy `en_core_web_sm`, full pipeline (`tok2vec, tagger, parser,
  attribute_ruler, lemmatizer, ner`), on the Surface, 2026-12-22:
  median **82.3 chunks/s, 96.4 KB/s, 12.15 ms/chunk** (15,538 tokens/s) over
  1,000 × 1,200-char chunks. Extrapolates to roughly **8–9 minutes** for
  ~42–44k chunks before storage/filtering overhead; allowing overhead,
  probably a 10–15 minute job — much cheaper than the ~1-hour embedding run.
- A faster row (157 chunks/s, 6.37 ms/chunk) disabled parser + NER. That
  does **not** measure the entity-extraction configuration layer 4 needs,
  because disabling NER removes entity extraction itself. Benchmark
  `tok2vec + ner` with everything else off next; it should be faster than
  the full pipeline while keeping entities.
- Remaining spaCy question is quality on real data, not speed: useful
  entities vs junk, entities per chunk, type mix, especially
  Portuguese/mixed-language text and code/filenames.
- Embedding: ~1 hour for the corpus (measured). Everything else above is
  estimate until benchmarked on the Surface.

## Options researched

Research done 2026-12-22 into GraphRAG, summary/hierarchical RAG, HiRAG and
related systems, costed against this corpus and machine. Summary of each
option and the verdict:

### Microsoft GraphRAG — ruled out

LLM extracts entities and relationships from **every** chunk, builds a
knowledge graph, detects communities, writes community reports, and answers
global questions by map-reducing over the reports. MIT-licensed but largely
in maintenance mode; local models only via OpenAI-compatible/LiteLLM
endpoint configuration, no supported local tutorial. Indexing is per-chunk
LLM extraction over ~42k chunks, and global queries can take many LLM calls
each. Too expensive to index **and** to query on the Surface. (Hierarchical
summaries are much cheaper to index than GraphRAG precisely because they
skip per-chunk extraction, entity merging, graph construction, community
detection and community reports.)

### Fuller RAPTOR — ruled out (limited version kept as layer 5)

Recursively cluster and LLM-summarise all chunks into a tree of summaries,
then retrieve across levels. No graph, no entities. The shape is good; the
full version summarises far too much for this machine. Adopt the shape
(cluster → summarise representatives), not the library or the full tree.

### LightRAG — deferred, pilot only in principle

Per-chunk LLM extraction into a graph, no precomputed community reports,
dual-level keyword retrieval over entities/relations and themes, graph
neighbours plus source chunks, incremental inserts, first-class Ollama
support, MIT, actively developed. Cautions: default stores are
in-memory/not production-oriented, and its server binds `0.0.0.0` with auth
off by default (bind localhost if ever used). Query cost is higher than
plain/summary RAG (keyword-extraction call + answer call with large
context). Full-corpus extraction on the Surface is not viable; see pilot
notes below.

### MiniRAG — deferred, pilot only in principle

Small-model heterogeneous chunk/entity graph; its paper's small-model
setting used all-MiniLM, conceptually close to this stack. Still per-chunk
extraction, and quiet research code, so setup is less predictable.

### nano-graphrag / fast-graphrag — read, don't depend

nano-graphrag: small MIT implementation with an Ollama example, but inserts
recompute communities/reports. fast-graphrag: incremental graph retrieval
without community reports, so it does not alone solve global-theme
questions, and appears dormant. Steal ideas if useful; do not build on them.

### LlamaIndex PropertyGraphIndex / LangChain graph approaches — not chosen

Possible, but they keep the per-chunk extraction cost and add framework /
database complexity beside working Chroma code. LangChain + Neo4j
specifically not recommended here.

### HiRAG (two unrelated systems) — research only

- Huang et al. (arXiv:2503.10150): GraphRAG plus a RAPTOR-like hierarchy
  inside the graph, summary entities, bridge retrieval. A superset of
  GraphRAG cost, no clear incremental story. Steal only the
  bridge-retrieval idea.
- Zhang et al. (arXiv:2408.11875): query-time decomposition / multi-hop QA,
  no graph, no summarisation. Steal only the decomposition-prompt idea.

### HyGRAG — research only

Hybrid graph with chunk and entity nodes, iteratively clustered and
summarised into a hierarchy, retrieval across levels with community
expansion; reported ~9.7% multi-hop improvement in its paper. Clever, but a
superset of GraphRAG indexing cost and expensive at query time. Not a
cheaper alternative.

### spaCy co-occurrence graph — kept as layer 4

See layer 4 above. The only graph option whose indexing cost is measured
cheap on this machine, because there is no LLM in the indexing loop.

### Pilot notes (LightRAG / MiniRAG)

A pilot means a small controlled trial before committing: run on 500–1,000
chunks, measure time and quality, compare against spaCy on the same slice,
then decide. Illustrative extraction maths (not measurements): at
5 s/chunk, ~42,000 chunks ≈ 58 hours; 15 s/chunk ≈ 175 hours;
30 s/chunk ≈ 350 hours.

Verdict: skip the pilot for now. Setup alone is likely 1–3 hours for
LightRAG if smooth (half a day if dependencies/config fight), more for
MiniRAG, and they help relationship questions rather than the
global-question problem this plan exists to solve. Build statistics +
cluster cards + router first; revisit a graph pilot only if relationship
questions fail in practice. Cheaper cost check if ever needed: run an
extraction prompt on 20 chunks with the existing Ollama model (zero library
setup) and measure seconds/chunk and extraction quality directly. A spaCy
pilot, by contrast, is roughly 20–45 minutes to install, download the small
model, and run a sample — and the speed part is already measured.

## Build order

- [x] 0. Prerequisite fixes A–D from the repository review (extraction,
      README, citations, central config) — done in Simple-RAG and synced
      2026-12-24. Fix E (configurable directory-filter rules) remains open
      and can be done alongside layer 2.
- [ ] 1. Confirm actual Chroma chunk count and corpus stats (read-only
      inspection; print counts/extensions/metadata keys, no document text).
- [ ] 2. Statistics/metadata layer (`stats.py`) + extractive cluster cards
      (`clusters.py`).
- [ ] 3. Router v1 (`router.py`): vector + statistics + cards, one
      capped-context answer call, wired into `main.py`.
- [ ] 4. Test with an evaluation set covering all four question types:
      specific, global, count/inventory, relationship. Keep the set fixed
      so layer changes can be compared.
- [ ] 5. Benchmark spaCy NER-only on a real sample (entities/chunk, type
      mix, junk rate, extrapolated full-run time); add the entity layer
      (`entities.py`) if quality is good.
- [ ] 6. Benchmark one cluster-summary call; add summaries
      (`summaries.py`) only if the measured cost fits the chosen indexing
      budget.
- [ ] 7. Incremental updates: changed file → re-embed, update stats, mark
      its cluster stale, update spaCy mentions, refresh summary only if
      needed.

## Failure modes to watch

- Router misclassification: a global question routed to raw chunks (or the
  reverse) gives a confident wrong-shaped answer. Mitigations: two-layer
  retrieval when ambiguous, manual override, evaluation set.
- Cluster cards/summaries going stale as files change; decide staleness
  tolerance (open question below) and mark stale clusters explicitly.
- Summary hallucination in layer 5; cards (layer 3) stay as the factual
  fallback, and summaries should cite their representative chunks.
- spaCy junk entities from code/filenames and alias splitting; filter and
  normalise before trusting counts.
- Context blow-up at query time; the cap is a feature, not a limitation.
- Derived personal data leaking into this public repo; see privacy rule.

## Open questions

- Indexing budget: ~30 minutes, ~1 hour, or overnight/resumable?
- Actual Chroma chunk count.
- Corpus language mix (English / Portuguese / code proportions) — decides
  spaCy model and expected entity quality.
- Current chat model and its measured generation speed on the Surface.
- Are summaries allowed to be stale between incremental update runs?
- Import `uv.lock` from Simple-RAG, or regenerate it here?
- Which module naming set: `stats.py`/`clusters.py`/`summaries.py`, or the
  review's `statistics.py`/`cluster_builder.py`/`cluster_cards.py`/
  `retrieval.py`/`answer.py`? (`extractors.py` is settled: the synced code
  uses `extraction.py`.)
- Corpus format proportions: how much of the 34–44 MB is PDF/DOCX/ODT/RTF/
  SQLite vs plain text? (Extractors now exist — fix A — so this now only
  affects expected index size/quality, not urgency.)
- Directory filters: move global `docs`/`examples`/`vendor` exclusions to
  configurable path rules (fix E)?
- ~~Verify models / decide `top_k`~~ — resolved by fix D: `config.toml`
  holds `all-minilm` embeddings, Llama 3.2 1B chat, `top_k = 5` (initial
  values, not measured optima).

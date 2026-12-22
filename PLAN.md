# local-rag — plan

Last updated: 2026-12-22

## Problem

Plain top-k vector RAG answers specific questions well, but global questions
("what is in my dataset?", "what are the main themes?") fail: the model only
sees the chunks most similar to the question, and no retrieved chunk describes
the whole corpus. Increasing top-k adds biased fragments; it does not create
a global view.

## Constraints

- Machine: Surface Pro 7, Intel i5-1035G4 (4 cores), 8 GB RAM, CPU-only.
- Corpus: roughly 34–44 MB of personal text files.
- Chunking: 1,200 characters, 150 overlap → roughly 42,000–44,000 chunks
  (estimated; actual Chroma count still to confirm).
- Embedding the corpus took about 1 hour.
- Both indexing cost and query cost matter. Heavy precomputation is not free.
- Query target: one LLM answer call with a capped context (~2–4k tokens),
  because CPU prefill/generation dominates latency.

## Agreed design (hybrid router)

Layers, cheapest first:

1. **Vector RAG (existing)** — Ollama embeddings + ChromaDB. Specific
   questions. Keep as the base layer.
2. **Corpus statistics & metadata** — file counts, folders, extensions,
   sizes, dates in SQLite/JSON, computed at index time. Exact answers to
   inventory/count questions. Almost no indexing cost.
3. **Extractive cluster cards (no LLM)** — cluster existing embeddings into
   ~48–64 themes; per cluster store keywords, entities, file types, counts,
   and representative chunks. Global questions retrieve cards, not raw chunks.
   No LLM writing at index time, so cards are factual and cheap.
4. **spaCy entity layer (optional, measured cheap)** — NER-only pipeline
   (`tok2vec + ner`, everything else off) plus EntityRuler for project names.
   Entities → nodes, same-chunk co-occurrence → weighted edges (PMI) in
   SQLite. Answers entity inventory and relationship-tracing questions;
   source chunks are pulled for the LLM to answer from. spaCy never answers
   the user itself.
5. **Limited LLM cluster summaries (conditional)** — one short summary per
   cluster from its card + representative chunks (~48–64 calls, not 42k).
   Add only if a measured benchmark fits the indexing budget.

**Router:** cheap rules classify each question (specific / global / count /
relationship), retrieve evidence from the matching layer(s), merge and cap
the context, then make one LLM answer call with citations. Ambiguous
questions retrieve from two layers; a manual override (force global mode)
should exist.

## Measured numbers

- spaCy `en_core_web_sm`, full pipeline, on the Surface (2026-12-22):
  82.3 chunks/s, 96.4 KB/s, 12.15 ms/chunk over 1,000 × 1,200-char chunks.
  Extrapolates to roughly 8–9 minutes for ~42–44k chunks before
  storage/filtering overhead.
- A faster 157 chunks/s row disabled parser + NER; that does not measure the
  entity-extraction configuration this design needs. Benchmark
  `tok2vec + ner` (parser/tagger/lemmatizer/attribute_ruler off) next.
- Remaining spaCy question is quality on real data: useful entities vs junk,
  especially Portuguese/mixed-language text and code/filenames.

## Ruled out

- **Microsoft GraphRAG** — per-chunk LLM extraction plus community reports
  plus multi-call global search. Too expensive to index and to query here.
- **Fuller RAPTOR** — recursively LLM-summarising all chunks. The limited
  representative-chunk version (layer 5) is the affordable subset.
- **HiRAG / HyGRAG as systems** — hierarchy stacked on a graph; superset of
  GraphRAG cost. Research only; possibly steal bridge-retrieval ideas later.

## Deferred

- **LightRAG / MiniRAG pilot** — amber, pilot-only in principle, but setup
  time (likely 1–3 hours for LightRAG, more for MiniRAG) is not worth it now:
  they help relationship questions, not the global-question problem. Revisit
  only if relationship answers fail in practice. Cheaper cost check if ever
  needed: run an extraction prompt on 20 chunks with the existing Ollama
  model and extrapolate seconds/chunk.

## Build order

1. Confirm actual Chroma chunk count and corpus stats.
2. Statistics/metadata layer + extractive cluster cards.
3. Router v1: vector + statistics + cards, one capped-context answer call.
4. Test with an evaluation set: specific, global, count, relationship
   questions.
5. Benchmark spaCy NER-only on a real sample (entities/chunk, type mix,
   junk rate); add the entity layer if quality is good.
6. Benchmark one cluster-summary call; add summaries only if the measured
   cost fits the chosen indexing budget.
7. Incremental updates: changed file → re-embed, update stats, mark its
   cluster stale, update spaCy mentions, refresh summary only if needed.

## Open questions

- Indexing budget: ~30 minutes, ~1 hour, or overnight/resumable?
- Actual Chroma chunk count.
- Corpus language mix (English / Portuguese / code proportions).
- Current chat model and its measured generation speed on the Surface.
- Are summaries allowed to be stale between incremental update runs?




EXTRA-------------------------

Repository review: Simple-RAG → local-rag
My main recommendation is to build local-rag on top of Simple-RAG, not start another RAG implementation. You already have most of the expensive foundation: file discovery, filtering, chunking, Ollama embeddings, persistent ChromaDB storage, incremental indexing and basic question answering.

The proposed architecture is a sensible next step. It addresses a real limitation in the existing implementation: your current system retrieves a handful of relevant chunks, but has no representation of the dataset as a whole.

I inspected the default main branch of both repositories, including the implementation files, configuration, dependency definitions, tests and planning document.
Reuse existing foundation
Add new retrieval layers

1. What you already have
Source: Simple-RAG repository
Capability	Current implementation	Assessment
File discovery	dataset.py	Keep
File filtering	dataset.py	Keep, refine
Chunking	indexer.py	Keep initially
Embeddings	Ollama all-minilm	Reuse
Vector storage	Persistent ChromaDB	Keep
Incremental indexing	Stable IDs and file hashes	Keep
Basic retrieval	main.py, top 3	Improve
LLM answering	Ollama, Llama 3.2 1B	Keep initially
Source citations	Not implemented in answers	Add
Corpus statistics	Scan report only	Add
Global themes	Not implemented	Add
Entity relationships	Not implemented	Optional
The most important thing: reuse your existing embeddings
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
2. Things that need fixing in Simple-RAG
There are a few issues worth resolving before adding the new architecture.
A. Document extraction is not actually implemented for all supported formats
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
Format	Required implementation
TXT, MD	Existing UTF-8 loader
JSON, JSONL	Existing loader, optionally format-aware
Python, JS, TS, SQL	Existing loader
HTML, XML	Extract meaningful text, remove markup where appropriate
PDF	pypdf text extraction
DOCX	python-docx
ODT	odfpy
RTF	Add an RTF text extractor
SQLite	Separate, explicitly configured database extraction
Do not necessarily support all these formats immediately. First determine which ones account for a meaningful proportion of your 34–44 MB corpus.

I would also reconsider MIN_FILE_BYTES = 256. A short personal note can be useful despite being smaller than 256 bytes.

Relevant code: dataset.py.
B. The README doesn't match the actual code
There is a small but important documentation inconsistency.

The current implementation has two distinct entry points:
- build_database.py discovers files and indexes them.
- main.py performs question answering.
But the README describes main.py as the indexing entry point.

It also refers to tests/test_main.py, whereas the repository contains tests/test_build_database.py.

I would correct this before building more functionality.

Suggested commands:
# Index the dataset
uv run python build_database.py

# Ask questions
uv run python main.py

# Run tests
uv run python -m unittest discover -s tests


Relevant files: README.md, build_database.py, main.py.
C. Retrieval throws away useful source information
Your Chroma query already requests:
include=["documents", "distances", "metadatas"]


But retrieve() only returns the document and similarity.

It discards the filename, original path and chunk index, even though these are available.

That prevents the answering model from reliably identifying its sources.

Change the retrieval result to retain:
{    "chunk_id": chunk_id,    "text": document,    "filename": metadata["filename"],    "path": metadata["path"],    "chunk_index": metadata["chunk_index"],    "similarity": similarity,}


Then give every retrieved source a reference such as:
[S1] Documents/project-a/notes.md, chunk 12
[S2] Documents/research/topic.md, chunk 4


Ask the model to cite its claims using [S1], [S2], etc.

This should be applied to both vector retrieval and representative chunks from your future cluster cards.
D. Configuration is scattered
Currently:
- indexer.py defines the embedding model and chunking.
- main.py independently defines the embedding and chat models.
- database.py defines the Chroma path and collection.
- dataset.py loads scan directories from TOML.
This creates an avoidable risk of indexing with one embedding model and querying with another.

Move these settings into a central configuration file.

For example:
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


These are initial configuration values, not measured optimal settings.

Also make database.py the single place responsible for opening ChromaDB. main.py currently constructs another client and collection rather than reusing the database module.
E. Review the directory filters
Your filtering is quite comprehensive, which is good.

However, excluding directory names such as docs, examples and vendor globally can also exclude legitimate personal material.

For example, a folder called Documents/Research/docs might contain exactly the information you want.

I would eventually move these exclusions into configurable path rules rather than relying exclusively on directory names.
3. What the upgraded system will give you
The biggest improvement is that you will have four different ways of accessing your information.
1. Specific knowledge — Vector RAG

Existing functionality.

Example: "What did I write about the ESP32 display problem?"

Retrieves relevant original chunks and provides source citations.


2. Exact inventory — SQLite statistics

New functionality.

Examples:
- How many files have I indexed?
- How much Markdown versus Python do I have?
- Which folders contain the most information?
- What is the oldest document?
- How many chunks belong to each project?
These should be answered directly from the database, not guessed by an LLM.


3. Global understanding — Cluster cards

New functionality.

Examples:
- What are the main themes in my files?
- What do I spend most of my time researching?
- What are the main projects represented in my dataset?
- What subjects appear repeatedly?
- Give me an overview of my knowledge base.
Instead of asking Chroma for three similar chunks, the model receives a condensed representation of the entire dataset.


4. Entity and relationship tracing — Optional spaCy

Examples:
- Which projects mention ESP32?
- Which technologies appear together?
- Where have I mentioned a particular library?
- Which documents mention the same people or projects?
This adds an entity index and co-occurrence information. Co-occurrence indicates association, not necessarily a real semantic relationship, so the original chunks must support the answer.



The important difference is that these layers complement one another. You are not replacing vector RAG with clustering.
4. Architecture I recommend
I would implement the following structure while retaining your existing code wherever possible.
Indexing pipeline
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



Question answering pipeline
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


Suggested project structure
I would evolve the existing code into something like this:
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

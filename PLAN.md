# local-rag — plan

Last updated: 2026-12-22

This is the full plan: what exists, what the problem is, every option that was
researched, what each one costs on the target machine, what was decided and
why, and the order to build it in. Nothing here is implemented yet beyond the
imported Simple-RAG codebase (layer 1).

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
| `dataset.py` | Discovers and filters personal text files (cache/toolchain/hidden/log filtering), loads file contents |
| `indexer.py` | Chunks files (1,200/150), embeds via Ollama `all-minilm`, incremental upserts into Chroma with stable chunk IDs (hash of path, file hash, embedding model, chunk size, overlap, chunk index); metadata carries filename, path, file hash, chunk index |
| `database.py` | Chroma persistent client, `chroma_db/`, collection `computer_files_minilm`, cosine distance |
| `build_database.py` | Entry point: discover files, index them |
| `main.py` | Chatbot: embeds the question, retrieves top chunks, answers |
| `export.py` | Copies the selected dataset out without touching the database |
| `tests/` | Tests for dataset filters, indexer, export, build_database, plus a concurrency benchmark |
| `config.example.toml`, `pyproject.toml`, `requirements.txt`, `setup.sh` | Configuration and setup |

This is layer 1 of the design below. Everything else is new. Proposed new
modules, following the existing flat layout: `stats.py` (layer 2),
`clusters.py` (layer 3), `entities.py` (layer 4), `summaries.py` (layer 5),
`router.py` (question classification + evidence merge, called from
`main.py`).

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

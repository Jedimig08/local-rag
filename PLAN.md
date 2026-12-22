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

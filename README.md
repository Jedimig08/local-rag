# local-rag

Local RAG over personal data, designed to answer both specific questions and
global questions about the whole dataset, running on a Surface Pro 7
(i5-1035G4, 8 GB RAM).

Current status: the Simple-RAG codebase has been imported as the starting
point (`main.py`, `dataset.py`, `indexer.py`, `database.py`, `export.py`,
`build_database.py`, and `tests/`). See [PLAN.md](PLAN.md) for the agreed
design, costs, build order, and open questions for adding global-question
support on top of it.

## Design in one paragraph

Keep plain vector RAG (Ollama embeddings + ChromaDB) for specific questions.
Add corpus statistics/metadata for exact inventory answers, extractive cluster
cards (reusing existing embeddings, no LLM at index time) for global themes,
and a cheap rule-based router that sends each question to the right layer and
answers with one capped-context LLM call. spaCy entity extraction is a
measured-cheap optional layer for entity inventory and relationship tracing.
Limited LLM cluster summaries are added only if a measured benchmark fits the
indexing budget.

## Licence

MIT. See [LICENSE](LICENSE).

# Retrieval quality & Colab smoke-test notes

Updated: 2026-12-26

## What happened

1. Fixed the Colab indexing safety, validation, and runtime setup issues in commit `3836e3f` (`Harden Colab indexing safety, validation, and runtime setup`), including:
   - Auto-installing `uv` and `zstd` when missing on Colab.
   - Failing loudly on empty datasets or zero readable files.
   - Adding prune safety limits (`--force-prune` to override) and scan-root name validation.
   - Cleaning up stale chunks when a file becomes empty.
   - Atomic `local-rag-results.zip` saves to Google Drive.
   - Deriving Colab `config.toml` from `config.example.toml`.
2. Ran `colab_index.ipynb` on Google Colab against the dataset (699 files, ~50 MB), downloaded `local-rag-results.zip`, and restored `chroma_db/` locally.
3. Queried the restored index locally with `uv run python main.py`.
4. Observed poor retrieval and a confused answer on a broad question about ChatGPT conversations:
   - Retrieved 5 chunks with similarity `0.49`–`0.52` from raw ChatGPT export files (`conversations-002.json`, `conversations-003.json`, e.g. chunk `3553`, `3560`, `3562`, `4747`, `4748`).
   - The 1B chat model produced a vague, confused response from those fragments.

## Why this happened

1. **Global question vs. plain `top_k = 5` retrieval (`main.py`):**
   Broad/summary questions (e.g. *"what did I talk about with ChatGPT?"*) cannot be answered from 5 isolated 1,200-character chunks out of thousands of chunks. As documented in `PLAN.md`, this requires a precomputed global view (corpus stats, conversation-title/topic summaries, and query routing).
2. **Raw JSON extraction (`extraction.py`):**
   `.json` files are currently extracted as raw plain text (`EXTENSION_EXTRACTORS[".json"] = "text"`). Large ChatGPT export files (`conversations-*.json`) therefore get chunked with raw JSON braces, UUIDs, node IDs, and metadata, and chunks in the middle of a file lose the conversation title and context.
3. **Small 1B chat model (`config.toml`):**
   `hf.co/bartowski/Llama-3.2-1B-Instruct-GGUF:latest` is too small to synthesize noisy JSON fragments reliably and can confuse speaker perspective ("you" vs. "me").
4. **Small embedding model without hybrid search (`all-minilm`):**
   Pure vector similarity with `all-minilm` over raw JSON dumps yields low-relevance matches (~0.50) for high-level queries.

## Next steps (ordered from fastest to biggest impact)

1. **Upgrade local chat model (no re-index needed):**
   Switch `models.chat` in local `config.toml` to a stronger 3B–4B Q4 model (e.g. `qwen2.5:3b` or `llama3.2:3b`, within the 8 GB RAM ceiling noted in `PLAN.md`), and test raising `rag.top_k` (e.g. `10`–`15`) for specific questions.
2. **Add a clean ChatGPT `conversations-*.json` extractor (`extraction.py`, requires re-index):**
   Parse ChatGPT export JSON into clean readable turns (`Title`, date, `User:`, `Assistant:`) instead of indexing raw JSON syntax and metadata.
3. **Implement the global-question layer (`PLAN.md`):**
   Precompute corpus statistics, conversation-title / cluster summaries, and route broad questions to those summaries instead of raw top-k chunks.

# Colab indexing plan (notebook only)

Status: **plan only — the notebook is not in the repo yet.**
Updated 2026-12-25.

## Goal

Index on Google Colab instead of the Surface Pro 7 during development, every
time a re-index is needed, to save time. The dataset is just text files and
not big (roughly 34-44 MB), so the design stays as simple as possible:

**One notebook + one Google Drive folder. No indexing-code changes.**

## Drive layout

```text
MyDrive/local-rag-colab/
    dataset/                  <- normal folder of .txt files
    local-rag-results.zip     <- finished index, saved back by Colab
```

No dataset zip is needed. The only zip is the finished `chroma_db` coming
back, because it is a folder of many internal Chroma files and one zip moves
safely. Raw embeddings alone are not exported: the app also needs chunk
text, metadata, IDs, and Chroma's search index, all inside `chroma_db`.

## What Miguel does

1. Put/update the text files in `MyDrive/local-rag-colab/dataset/`.
2. Open the notebook in Colab and press **Run all**.
3. Wait for indexing.
4. Get `local-rag-results.zip` back from Drive (the notebook also triggers a
   browser download), unzip it on the Surface, and replace `chroma_db`.
   Do not replace the local `config.toml` with the Colab one in the zip.

## What the notebook does

Settings cell:

```python
DRIVE_DIR = "/content/drive/MyDrive/local-rag-colab"
DATASET_DIR = f"{DRIVE_DIR}/dataset"
RESULTS_ZIP = f"{DRIVE_DIR}/local-rag-results.zip"
FRESH_INDEX = False        # True = ignore previous index, rebuild all
WITH_CHAT_MODEL = False    # True = also pull chat model for main.py
DOWNLOAD_RESULTS = True    # also download results zip in the browser
```

Then, in order:

1. Mount Drive; check `dataset/` exists; report file count and size.
2. Clone or pull `Jedimig08/local-rag`; run `uv sync --python 3.11`.
3. Copy `dataset/` from Drive to `/content/dataset` on Colab local disk.
   Indexing reads the local copy, not the slow Drive mount. At this size
   the copy is quick compared with embedding.
4. Restore the previous `chroma_db` from `local-rag-results.zip` in Drive
   when present, so unchanged files are skipped. `FRESH_INDEX = True`
   deletes it and rebuilds from scratch (use after changing the embedding
   model or chunking).
5. Generate a Colab `config.toml` from `config.example.toml` with
   `scan_dirs = ["/content/dataset"]` and `batch_size = 128`.
6. Install/start Ollama; pull `all-minilm` (chat model only if
   `WITH_CHAT_MODEL = True`).
7. Run the existing indexer, answering its confirmation prompt:
   `printf 'y\n' | uv run python build_database.py`.
8. Zip `chroma_db/` plus the Colab `config.toml` into
   `local-rag-results.zip`, save it back to Drive, and download it.

Optional last cell: ask one question in Colab with `main.py` when the chat
model was pulled.

## How the database gets back

Colab cannot write directly to the Surface, so the return is automatic until
the download, then manual:

```text
Colab chroma_db -> local-rag-results.zip -> Drive + browser download
                -> unzip on Surface -> replace local chroma_db
```

Drive is also the safety copy: if the Colab runtime dies before the
download, the results zip is still in Drive. Next session, the notebook
restores it and the indexer skips unchanged files (same path, content hash,
model, chunk settings, extractor), re-embeds changed files, and leaves
deleted files' chunks behind until a fresh rebuild.

## Known limitations (accepted for v1)

- Stored paths are `/content/dataset/...`, so citations show Colab paths
  and later local indexing may duplicate chunks. Fixing that needs the
  portable logical-path code change, deferred until the round trip is
  routine.
- No pruning of deleted files; use `FRESH_INDEX = True` to clean up.
- Unzipping and swapping `chroma_db` on the Surface is manual. A local
  importer script could automate it later.
- Notebook cells are syntax-checked but not yet executed on Colab; the
  first real run is a smoke test.

## Implementation checklist

1. Add the notebook as `colab_drive_folder.ipynb` in the repo (cells as
   described above; exact prepared version was syntax-checked locally).
2. Miguel creates `MyDrive/local-rag-colab/dataset/` with the text files.
3. Smoke-test one Colab run; record indexing time vs the Surface.
4. Download the results, swap `chroma_db`, and confirm `main.py` answers
   with citations.
5. Only then consider v2: portable paths, pruning, local importer.

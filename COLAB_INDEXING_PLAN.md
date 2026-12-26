# Colab indexing plan (v2: notebook + Python code)

Status: **implemented and smoke-tested on Colab.**
Updated 2026-12-26.

## Goal

Index on Google Colab instead of the local laptop during development, every
time a re-index is needed, to save time. The dataset is just text files and
not big (tens of MB).

For the user, the end result is still just a notebook: open it in Colab, press
**Run all**, get the finished index back. The difference from a
notebook-only version is underneath: the notebook cells stay small and call
normal Python files in the repo, and the indexing code is improved so the
index works cleanly back on the local machine.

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

## User workflow

1. Put/update the text files in `MyDrive/local-rag-colab/dataset/`.
2. Open `colab_index.ipynb` in Colab and press **Run all**.
3. Wait for indexing.
4. Get `local-rag-results.zip` back from Drive (the notebook also triggers a
   browser download), unzip it locally, and replace `chroma_db`.
   Do not replace the local `config.toml` with the Colab one in the zip.

One-time local setup: give the dataset root the same name in the local
`config.toml` as on Colab, so both machines call the same file
`dataset/notes/a.md` even though the real folders differ:

```toml
scan_dirs = [
    { name = "dataset", path = "/path/to/dataset" }
]
```

## What happens when Run all is pressed

The notebook cells only do three things: hold the settings, mount Drive and
clone/pull the repo, then run `colab_index.py` and download the results.
Settings:

```python
DRIVE_DIR = "/content/drive/MyDrive/local-rag-colab"
FRESH_INDEX = False        # True = ignore previous index, rebuild all
WITH_CHAT_MODEL = False    # True = also pull chat model for main.py
DOWNLOAD_RESULTS = True    # also download results zip in the browser
```

`colab_index.py` (stdlib-only, so it runs before dependencies exist) then:

1. Checks `dataset/` exists in Drive; reports file count and size.
2. Copies it to `/content/dataset` on Colab local disk. Indexing reads the
   local copy, not the slow Drive mount.
3. Restores the previous `chroma_db` from `local-rag-results.zip` in Drive
   when present, so unchanged files are skipped. `FRESH_INDEX = True`
   deletes it and rebuilds (use after changing model or chunking).
4. Generates a Colab `config.toml` with a named `dataset` scan root and
   `batch_size = 128`; installs dependencies with `uv sync --python 3.11`.
5. Installs/starts Ollama; pulls `all-minilm` (chat model only if asked).
6. Runs the indexer: `uv run python build_database.py --yes --prune-missing`.
7. Zips `chroma_db/` plus the Colab `config.toml` into
   `local-rag-results.zip`, saves it back to Drive, and downloads it.

## Code changes in the repo

- `colab_index.ipynb`: the small notebook the user opens.
- `colab_index.py` (new): the automation above, testable outside Colab.
- `config.py`: `scan_dirs` entries may be named roots
  (`{ name = "dataset", path = "..." }`); plain paths still work and
  default the name to the folder name.
- `dataset.py`: `logical_path()` maps a file to
  `dataset/notes/a.md` — same on every machine when the root name matches.
- `indexer.py`: chunk IDs and metadata use the logical path, so citations
  and incremental indexing match between Colab and the local machine with no
  duplicates. Legacy absolute-path chunks are cleaned up on re-index.
  `prune_missing()` deletes chunks for files removed from the dataset,
  only for configured roots and only after a failure-free run.
- `build_database.py`: `--yes` skips the confirmation prompt;
  `--prune-missing` enables pruning. Interactive use is unchanged.
- `config.example.toml`, `README.md`: named-root example and Colab section.
- Tests: named roots, logical paths, config rendering, dataset copy/zip
  safety, prune scope, automation flags.

This code was prepared and tested locally once already (31 tests passed with
stubbed Chroma/Ollama/extraction), then set aside in favour of reviewing
this plan first. It has not been executed on Colab itself.

## How the database gets back

Colab cannot write directly to the local machine, so the return is automatic until
the download, then manual:

```text
Colab chroma_db -> local-rag-results.zip -> Drive + browser download
                -> unzip locally -> replace local chroma_db
```

Drive is also the safety copy if the runtime dies before the download, and
the source of the previous index for incremental runs: unchanged files are
skipped, changed files re-embedded, deleted files pruned.

## Known limitations

- Unzipping and swapping `chroma_db` locally is manual. A local
  importer script with an index manifest could automate it later.
- The root name must match in both configs; differently named roots are
  treated as different datasets.
- A real Colab smoke test has completed; record indexing time vs local runs.

## Implementation checklist

1. Re-read current repo files/commits; rebuild the prepared change if
   `main` has moved.
2. Apply the code changes above; run the full test suite with real
   dependencies (`uv run python -m unittest discover -s tests`).
3. Push as one commit; read files back; report the commit.
4. Create `MyDrive/local-rag-colab/dataset/`, set the local root
   name to `dataset`, and smoke-test one Colab run. (Done.)
5. Confirm the downloaded index answers locally with citations, and
   that a second Colab run skips unchanged files. (First run done;
   second-run incremental check remains.)

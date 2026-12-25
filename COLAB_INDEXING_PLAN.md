# Automatic Colab indexing plan

Status: **proposed plan only — not implemented in this repository yet.**
Written 2026-12-25 against `main` at commit `0ad046f`; updated later that day after Miguel simplified the design to a notebook-only Google Drive folder workflow (repo had since moved to `3281251` with unrelated export.py changes; this plan file was unchanged)
("changed filters to exclude configured path patterns").

Miguel's goal: during development, index on Google Colab instead of on the
Surface Pro 7 every time a re-index is needed, to save time. He uploads a
dataset he chooses, the existing local-rag code indexes it automatically,
and the resulting `chroma_db` can be downloaded or kept in Google Drive for
the next session.

The code in the appendices is the exact code Muse prepared and tested
locally. A push containing it was declined, so none of it has landed. This
file exists so Miguel can read the design and the code first and decide.


## Updated recommendation: notebook-only, Drive folder (v1)

Miguel simplified the design after reviewing the first version: the dataset
is just text files and not big (roughly 34-44 MB), so there is no need to zip
the dataset or change the indexing code first. The recommended v1 is **one
notebook plus one Google Drive folder**:

```text
MyDrive/local-rag-colab/
    dataset/                  <- normal folder of .txt files
    local-rag-results.zip     <- finished index, saved back by Colab
```

What Miguel does:

1. Put/update the text files in `MyDrive/local-rag-colab/dataset/`.
2. Open the notebook in Colab and press **Run all**.
3. Wait for indexing.
4. Get `local-rag-results.zip` back from Drive (the notebook also triggers a
   browser download), unzip it on the Surface, and replace `chroma_db`.
   Do not replace the local `config.toml` with the Colab one in the zip.

What the notebook does automatically:

1. Mounts Drive and checks the dataset folder exists, reporting file count
   and size.
2. Clones or pulls this repo and runs `uv sync --python 3.11`.
3. Copies `dataset/` from Drive to `/content/dataset` on Colab local disk.
   Indexing reads the local copy, not the slow Drive mount. At this dataset
   size the copy is quick compared with embedding; zipping the dataset is
   unnecessary.
4. Restores the previous `chroma_db` from `local-rag-results.zip` in Drive
   when present, so unchanged files are skipped on later runs.
   `FRESH_INDEX = True` ignores it and rebuilds from scratch.
5. Generates a Colab `config.toml` from `config.example.toml` with
   `scan_dirs = ["/content/dataset"]` and `batch_size = 128`.
6. Installs/starts Ollama and pulls `all-minilm` (chat model only when
   `WITH_CHAT_MODEL = True`).
7. Runs the existing indexer with `printf 'y\n' | uv run python
   build_database.py`, answering its confirmation prompt.
8. Zips the whole `chroma_db` folder plus the Colab `config.toml` into
   `local-rag-results.zip`, saves it back to Drive, and downloads it.

Why the results are a zip even though the dataset is not: `chroma_db` is a
folder of many internal Chroma files. One zip moves atomically and safely;
copying it file-by-file through the Drive mount is slow and can leave a
half-copied database if the runtime dies. Raw embeddings alone are not
exported, because the app also needs chunk text, metadata, IDs, and Chroma's
search index, all of which live in `chroma_db`.

Known v1 limitations, accepted for now:

- No code changes, so stored paths are still `/content/dataset/...`.
  Citations show Colab paths, and later local indexing may duplicate chunks.
  The portable logical-path design below (v2) fixes that if the
  Colab-to-Surface round trip becomes routine.
- No pruning: chunks for deleted files remain until a fresh rebuild. The
  v2 `--prune-missing` flag addresses that.
- The return step is manual: unzip the results and swap `chroma_db` on the
  Surface. Colab cannot write directly to the PC. A local importer script
  with an index manifest is a possible later addition.
- The notebook cells are syntax-checked but not yet executed on Colab.

The exact v1 notebook is Appendix E. Everything after this section is the
original fuller design (v2: `colab_index.py` driver, portable logical
paths, prune, tests), kept for reference if Miguel wants the more automatic
and portable version later. Where v1 and v2 disagree, v1 is the current
recommendation.

## The problem

Running the current code on Colab already works with only environment and
config setup: clone, `uv sync`, upload/unzip the dataset, point
`scan_dirs` at `/content/dataset`, install/start Ollama, pull `all-minilm`,
run `build_database.py`.

Two things stop that from being a good *repeated* workflow:

1. **Too many manual steps every session.** Colab runtimes are ephemeral:
   clone, dependency install, config creation, Ollama install/start/model
   pull, dataset upload/unzip, confirmation prompt, and zipping results all
   repeat every time.
2. **The index is not portable.** Chunk IDs and Chroma metadata currently
   store absolute file paths. The same file is
   `/content/dataset/notes/a.md` on Colab and something like
   `~/Data/notes/a.md` on the Surface, so citations show Colab paths and a
   later local indexing run can treat the same files as new and duplicate
   chunks next to the Colab ones.

## Design in one paragraph

Add named scan roots and machine-independent logical paths
(`dataset/notes/a.md`) for chunk IDs and metadata; add `--yes` and
`--prune-missing` automation flags to `build_database.py`; add a
stdlib-only `colab_index.py` that prepares the whole Colab environment and
runs the existing indexer; add a thin `colab_index.ipynb` notebook whose
"run all" is the user interface; optionally persist `dataset.zip` and the
previous results archive in Google Drive so unchanged files are skipped on
the next session.

## How it would work for Miguel

1. Zip the dataset he is comfortable uploading.
2. Open `colab_index.ipynb` in Colab and run all cells.
3. Upload `dataset.zip` when asked, unless Drive persistence is enabled and
   the zip is already in Drive.
4. The notebook clones or pulls this repo, then runs `colab_index.py`.
5. The script unpacks the dataset, generates `config.toml`, installs
   dependencies and Ollama, pulls the embedding model, restores the previous
   index from Drive if available, indexes, prunes chunks for files missing
   from the snapshot, and packages `local-rag-results.zip`.
6. The notebook downloads the results zip; with Drive enabled it is also
   saved back to Drive for the next session.

Settings at the top of the notebook: `USE_DRIVE`, `FRESH_INDEX`,
`WITH_CHAT_MODEL`, `DOWNLOAD_RESULTS`, `DRIVE_DIR`.

## How each piece works

### Named scan roots and logical paths (`config.py`, `dataset.py`)

`scan_dirs` entries may stay plain paths, or become tables:

```toml
scan_dirs = [
    { name = "dataset", path = "/content/dataset" }
]
```

Plain paths default the root name to the folder name; duplicate names get
deterministic `-2`, `-3` suffixes so old configs keep working.
`config.py` exposes `SCAN_ROOTS` (name + path) and keeps `SCAN_DIRS` for
existing code.

`dataset.logical_path()` maps a discovered absolute path to
`<root-name>/<relative path>` with forward slashes, choosing the longest
matching root. `load_file()` keeps the absolute `path` for reading the file
and adds `logical_path` for storage. The same dataset therefore produces
`dataset/notes/a.md` on Colab and on the Surface, provided both configs give
that root the same name. That name-matching step is the one manual thing
Miguel must do in his local `config.toml`.

### Portable IDs, legacy migration, pruning (`indexer.py`)

`index_file()` now uses the logical path for chunk IDs and for the stored
`path`/`logical_path` metadata, so citations read `dataset/notes/a.md`
instead of `/content/dataset/notes/a.md`. It also looks up legacy chunks
stored under the old absolute path and deletes them as obsolete, which
migrates an existing local index file-by-file on the next run. An emptied
file now removes its old chunks instead of leaving them behind.

`prune_missing(files)` deletes chunks whose logical path is under a
configured root but absent from the current discovered snapshot. It only
runs when requested and only after an indexing run with no failures, because
pruning is correct for a complete dataset snapshot and dangerous for a
partial scan. Legacy absolute-path chunks outside the logical roots are not
pruned.

### Automation flags (`build_database.py`)

`--yes` skips the interactive confirmation; `--prune-missing` enables the
prune step. Normal interactive use is unchanged. `main(argv=())` defaults
to no flags when called programmatically, and the CLI entry point passes
`sys.argv[1:]`.

### The Colab driver (`colab_index.py`, new)

Stdlib-only, so it can run before project dependencies exist. In order it:

1. finds the dataset zip (argument, Drive folder, or an already-unpacked
   dataset directory);
2. safely unzips it to `/content/dataset`, rejecting zip-slip paths, and
   flattens the common single-top-level-folder zip;
3. renders a Colab `config.toml` from `config.example.toml`: named
   `dataset` scan root, larger default batch size (128), optional model
   overrides, everything else preserved;
4. installs `uv` if needed and runs `uv sync --python 3.11`, so the locked
   dependencies are used;
5. deletes `chroma_db` for `--fresh`, otherwise restores the previous
   `local-rag-results.zip` from Drive when present;
6. installs Ollama if needed, starts `ollama serve` in the background,
   waits for its API, and pulls the embedding model (chat model only with
   `--with-chat-model`);
7. runs the existing indexer via
   `uv run python build_database.py --yes --prune-missing`;
8. zips `chroma_db/` plus `config.toml` as `local-rag-results.zip`, copies
   it to Drive if configured, and prints the elapsed time.

### The notebook (`colab_index.ipynb`, new)

Seven cells: settings, clone/pull, optional Drive mount and dataset upload,
run `colab_index.py`, an optional commented question cell, and download of
the results zip. It is deliberately thin; all logic lives in the script so
it can be tested outside Colab.

### Docs and example config (`README.md`, `config.example.toml`)

The example config shows named roots and explains name matching. The README
gains an "Automatic indexing on Google Colab (development)" section covering
the run-all flow, Drive persistence, fresh rebuilds after model/chunking
changes, logical paths, and Colab ephemerality.

## How Muse made and checked it

1. Re-read the current repo files and newest commits first (`0ad046f`), so
   the prepared change was based on the real current code, including the
   exclude-patterns change.
2. Traced where absolute paths enter the index: `dataset.load_file()` ->
   `indexer.index_file()` chunk IDs and metadata -> `main.py` citations.
   That trace is why logical paths, not just a Colab script, are part of the
   design.
3. Implemented the prepared change locally: named roots, logical paths,
   legacy-chunk cleanup, prune, automation flags, `colab_index.py`,
   notebook, README/config updates, and tests.
4. Ran the test suite locally with stubbed Chroma/Ollama/tqdm/extraction
   modules (the real dependencies are not installed in Muse's VM):
   **31 tests passed**, including new tests for named roots, machine-
   independent logical paths, config rendering, dataset flattening,
   zip-slip rejection, prune scope, and `--yes --prune-missing`.
5. Syntax-checked the Python files and JSON-validated the notebook.
6. Scanned the prepared files for personal data/secrets before the push
   attempt; the only hit was the already-public `mnadais` export example in
   the existing README.
7. Attempted one push of the 11 files. Miguel declined the approval, so
   nothing landed and the repo stayed at `0ad046f`. This plan file is the
   agreed next step instead.

Not verified: the notebook/script have **not** been executed on Google
Colab itself, and the full test suite has not run with real
ChromaDB/Ollama/extraction dependencies. First real Colab run should be
treated as a smoke test; paste any cell error back for a fix.

## Decisions and trade-offs

- **Logical paths over path rewriting.** Rewriting metadata after download
  would not fix chunk IDs, which hash the path. Storing logical paths from
  the start makes IDs and metadata portable together.
- **Root name must match across machines.** `dataset` on Colab and
  `Documents` locally would still be different logical paths. The README
  and example config call this out; there is no safe way to guess that two
  differently named roots are the same dataset.
- **Prune is opt-in.** The Colab snapshot workflow enables it; interactive
  local runs do not, so a partial scan cannot delete chunks by surprise.
- **Drive persistence is optional.** Without it every session re-uploads
  and re-indexes from scratch, which may still beat the Surface for full
  rebuilds. With it, unchanged files are skipped, but the dataset and index
  live in Google Drive, which is a privacy choice for Miguel.
- **Ollama install uses its official install script.** That is the normal
  Colab route, but it is still running a remote shell script; the plan
  keeps it visible in one place in `colab_index.py`.
- **No Simple-RAG sync in this change.** local-rag is the experimental
  successor; syncing shared files to Simple-RAG is a separate decision.

## Open questions for Miguel

1. Should Drive persistence be the default, or upload-every-time?
2. Is pruning missing files wanted in the Colab snapshot workflow?
3. Should the chat model be pulled by default so questions can be asked in
   Colab, at the cost of a bigger download each fresh session?
4. After this lands in local-rag, should the shared files also be synced to
   Simple-RAG?

## Implementation checklist if approved

1. Re-read current repo files and newest commits; rebuild the prepared
   change if `main` has moved since `0ad046f`.
2. Apply Appendix A diffs and add Appendix B/C/D files exactly as shown.
3. Run the full test suite with real dependencies (`uv run python -m
   unittest discover -s tests`).
4. Push as one commit, read the files back, and report the commit.
5. Update the Colab walkthrough page to the run-all notebook flow.
6. Miguel smoke-tests one real Colab session and reports timing/errors.

## Appendix A: diff for existing files

````diff
--- a/config.py
+++ b/config.py
@@ -22,10 +22,50 @@
 
 CONFIG = load_config()
 
-SCAN_DIRS = [
-    Path(folder).expanduser()
-    for folder in CONFIG["scan_dirs"]
-]
+def parse_scan_roots(entries):
+    """Parse scan_dirs entries into named roots.
+
+    Entries may be plain paths (the root name defaults to the folder name)
+    or tables such as ``{ name = "dataset", path = "/content/dataset" }``.
+    The name is the stable, machine-independent prefix stored in the index,
+    so the same dataset indexed on Colab and on a local PC produces the
+    same logical paths and chunk IDs when both configs use the same name.
+    """
+
+    roots = []
+    used_names = set()
+
+    for entry in entries:
+        if isinstance(entry, dict):
+            raw_path = entry["path"]
+            name = entry.get("name")
+        else:
+            raw_path = entry
+            name = None
+
+        path = Path(raw_path).expanduser()
+        if not path.is_absolute():
+            path = PROJECT_DIR / path
+        path = Path(path.absolute())
+
+        name = str(name or path.name or "root").strip()
+        if not name or "/" in name or "\\" in name or name in {".", ".."}:
+            raise ValueError(f"Invalid scan root name: {name!r}")
+
+        base_name = name
+        suffix = 2
+        while name in used_names:
+            name = f"{base_name}-{suffix}"
+            suffix += 1
+        used_names.add(name)
+
+        roots.append({"name": name, "path": path})
+
+    return roots
+
+
+SCAN_ROOTS = parse_scan_roots(CONFIG["scan_dirs"])
+SCAN_DIRS = [root["path"] for root in SCAN_ROOTS]
 EXCLUDE_PATTERNS = CONFIG.get("exclude_patterns", [])
 
 EMBEDDING_MODEL = CONFIG["models"]["embedding"]

--- a/config.example.toml
+++ b/config.example.toml
@@ -1,7 +1,10 @@
+# Plain paths work; named roots give the index stable logical paths.
+# Use the same name for the same dataset on every machine (for example
+# name = "dataset" locally and on Colab) so chunk IDs match.
 scan_dirs = [
-    "~/Documents",
-    "~/Desktop",
-    "~/Downloads"
+    { name = "Documents", path = "~/Documents" },
+    { name = "Desktop", path = "~/Desktop" },
+    { name = "Downloads", path = "~/Downloads" }
 ]
 exclude_patterns = [
     "**/app/src/main/assets/**",

--- a/dataset.py
+++ b/dataset.py
@@ -5,7 +5,7 @@
 from pathlib import Path
 
 from tqdm import tqdm
-from config import EXCLUDE_PATTERNS, PROJECT_DIR, SCAN_DIRS
+from config import EXCLUDE_PATTERNS, PROJECT_DIR, SCAN_DIRS, SCAN_ROOTS
 from extraction import ExtractionError, extract_file
 
 
@@ -217,6 +217,36 @@
     )
 
 
+def logical_path(filepath, roots=None):
+    """Return a machine-independent path for a discovered file.
+
+    The path is ``<scan-root-name>/<relative path>`` using forward slashes,
+    so indexing the same dataset from /content/dataset on Colab and from a
+    differently located folder on a PC yields identical index metadata and
+    chunk IDs, provided both configs give that root the same name.
+    """
+
+    path = Path(os.path.abspath(filepath))
+    candidates = []
+
+    for root in SCAN_ROOTS if roots is None else roots:
+        root_path = Path(root["path"]).expanduser()
+        if not root_path.is_absolute():
+            root_path = Path(os.path.abspath(root_path))
+        try:
+            relative = path.relative_to(root_path)
+        except ValueError:
+            continue
+        candidates.append(
+            (len(root_path.parts), f"{root['name']}/{relative.as_posix()}")
+        )
+
+    if candidates:
+        return max(candidates)[1]
+
+    return path.name
+
+
 def is_junk_filename(name):
     return bool(JUNK_FILENAME_PATTERN.fullmatch(name))
 
@@ -498,6 +528,7 @@
         return {
             "filename": os.path.basename(filepath),
             "path": os.path.abspath(filepath),
+            "logical_path": logical_path(filepath),
             "content": result.text,
             "file_hash": result.file_hash,
             "extractor": result.extractor,

--- a/indexer.py
+++ b/indexer.py
@@ -1,5 +1,5 @@
 from tqdm import tqdm
-from dataset import load_file, format_size
+from dataset import load_file, format_size, logical_path
 import hashlib
 import os
 import time
@@ -10,6 +10,7 @@
     CHUNK_OVERLAP,
     CHUNK_SIZE,
     EMBEDDING_MODEL,
+    SCAN_ROOTS,
 )
 
 
@@ -77,28 +78,35 @@
 
     filename = file_data["filename"]
     filepath = file_data["path"]
+    # Stored path/IDs use the machine-independent logical path so an index
+    # built on Colab matches the same dataset indexed locally.
+    stored_path = file_data.get("logical_path") or logical_path(filepath)
     content = file_data["content"]
     file_hash = file_data["file_hash"]
 
     # Split the file
     chunks = split_into_chunks(content)
 
+    # Retrieve previously indexed chunks for this file, including legacy
+    # chunks stored under the old absolute path so they can be migrated away.
+    old_ids = []
+    for candidate in {stored_path, filepath}:
+        existing = collection.get(
+            where={"path": candidate},
+            include=["metadatas"]
+        )
+        old_ids.extend(existing["ids"])
+    old_ids = sorted(set(old_ids))
+
     if not chunks:
-
+        if old_ids:
+            collection.delete(ids=old_ids)
         return "empty", 0
-
-    # Retrieve previously indexed chunks for this file
-    existing = collection.get(
-        where={"path": filepath},
-        include=["metadatas"]
-    )
-
-    old_ids = existing["ids"]
 
     # Generate IDs for the new chunks
     expected_ids = [
         make_chunk_id(
-            filepath,
+            stored_path,
             file_hash,
             i,
             file_data.get("extractor", "text"),
@@ -147,7 +155,7 @@
         # Create chunk IDs
         ids = [
             make_chunk_id(
-                filepath,
+                stored_path,
                 file_hash,
                 start + i,
                 file_data.get("extractor", "text"),
@@ -160,7 +168,8 @@
         metadatas = [
             {
                 "filename": filename,
-                "path": filepath,
+                "path": stored_path,
+                "logical_path": stored_path,
                 "file_hash": file_hash,
                 "chunk_index": start + i
             }
@@ -193,7 +202,36 @@
     return "indexed", len(chunks)
 
 
-def index_files(files):
+def prune_missing(files):
+    """Delete chunks for files no longer in the discovered snapshot.
+
+    Only chunks under the configured logical scan roots are considered, so
+    unrelated/legacy collections entries are left alone. Callers should use
+    this only when ``files`` is a complete snapshot of those roots (for
+    example a dataset zip indexed on Colab), not a partial scan.
+    """
+
+    current_paths = {logical_path(filepath) for filepath in files}
+    root_prefixes = tuple(f"{root['name']}/" for root in SCAN_ROOTS)
+    existing = collection.get(include=["metadatas"])
+
+    obsolete_ids = []
+    for item_id, metadata in zip(existing["ids"], existing["metadatas"]):
+        stored_path = (metadata or {}).get("logical_path") or (
+            metadata or {}
+        ).get("path", "")
+        if stored_path.startswith(root_prefixes) and (
+            stored_path not in current_paths
+        ):
+            obsolete_ids.append(item_id)
+
+    if obsolete_ids:
+        collection.delete(ids=obsolete_ids)
+
+    return len(obsolete_ids)
+
+
+def index_files(files, prune_missing_files=False):
 
     print("\nStarting indexing...\n")
 
@@ -277,6 +315,10 @@
 
             update_rate()
 
+    pruned_chunks = 0
+    if prune_missing_files and failed == 0:
+        pruned_chunks = prune_missing(files)
+
     # Final report
     print("\n========== INDEXING COMPLETE ==========")
 
@@ -288,6 +330,8 @@
     print("---------------------------------------")
 
     print(f"New chunks:        {total_chunks}")
+    if prune_missing_files:
+        print(f"Pruned chunks:     {pruned_chunks}")
     print(f"Total DB chunks:   {collection.count()}")
     print(
         f"Average rate:      "

--- a/build_database.py
+++ b/build_database.py
@@ -1,3 +1,5 @@
+import argparse
+import sys
 import tempfile
 from pathlib import Path
 
@@ -37,7 +39,28 @@
         print("Please enter 'y' or 'n'.")
 
 
-def main():
+def parse_args(argv=None):
+    parser = argparse.ArgumentParser(
+        description="Discover and index configured files."
+    )
+    parser.add_argument(
+        "--yes",
+        action="store_true",
+        help="skip the interactive indexing confirmation (automation/Colab)",
+    )
+    parser.add_argument(
+        "--prune-missing",
+        action="store_true",
+        help=(
+            "delete chunks for files missing from this complete scan "
+            "snapshot"
+        ),
+    )
+    return parser.parse_args(argv)
+
+
+def main(argv=()):
+    args = parse_args(argv)
 
     # PHASE 1: Discover readable files
     files = discover_files()
@@ -49,18 +72,18 @@
     report_path = create_index_report(files)
     print(f"Temporary index report: {report_path}")
 
-    if not confirm_indexing():
+    if not args.yes and not confirm_indexing():
         remove_index_report(report_path)
         print("Indexing cancelled.")
         return
 
     # PHASE 2: Send files to the indexer
     try:
-        index_files(files)
+        index_files(files, prune_missing_files=args.prune_missing)
     finally:
         remove_index_report(report_path)
 
 
 if __name__ == "__main__":
-    main()
+    main(sys.argv[1:])
     
--- a/README.md
+++ b/README.md
@@ -55,6 +55,33 @@
 
 The setup script does not install Ollama.
 
+## Automatic indexing on Google Colab (development)
+
+Use Colab when a full dev re-index would take too long on a small local PC.
+Open `colab_index.ipynb` in Colab (or open it from GitHub), zip the dataset
+you are comfortable uploading, and run all cells. The notebook clones/pulls
+this repo, uploads `dataset.zip`, then `colab_index.py` automatically:
+
+- installs dependencies with `uv sync --python 3.11`;
+- unpacks the dataset to `/content/dataset` (flattening one top-level folder);
+- generates a Colab `config.toml` with a named `dataset` scan root;
+- installs/starts Ollama and pulls the embedding model;
+- runs `build_database.py --yes --prune-missing` with the existing indexer;
+- zips `chroma_db/` plus `config.toml` as `local-rag-results.zip` for download.
+
+Set `USE_DRIVE = True` in the notebook to keep `dataset.zip` and the previous
+`local-rag-results.zip` in Google Drive. The previous index is restored before
+indexing, so unchanged files are skipped, and the updated results archive is
+saved back to Drive. Set `FRESH_INDEX = True` after changing the embedding
+model or chunking if you want a clean rebuild.
+
+Index metadata and chunk IDs use logical paths such as
+`dataset/notes/example.md`, not machine-specific absolute paths. Give the
+same dataset the same scan-root name in your local `config.toml`
+(`{ name = "dataset", path = "..." }`) and an index built on Colab matches
+the same dataset indexed locally. Colab sessions are ephemeral: download the
+results archive or use Drive persistence before the runtime ends.
+
 ## Configure which directories to scan
 
 `config.toml` is local, ignored by Git, and is not overwritten by `setup.sh`.
@@ -63,9 +90,9 @@
 
 ```toml
 scan_dirs = [
-    "~/Documents",
-    "~/Desktop",
-    "~/Downloads"
+    { name = "Documents", path = "~/Documents" },
+    { name = "Desktop", path = "~/Desktop" },
+    { name = "Downloads", path = "~/Downloads" }
 ]
 exclude_patterns = [
     "**/app/src/main/assets/**",

--- a/tests/test_build_database.py
+++ b/tests/test_build_database.py
@@ -26,7 +26,7 @@
                 redirect_stdout(output):
             build_database.main()
 
-        index_files.assert_called_once_with(files)
+        index_files.assert_called_once_with(files, prune_missing_files=False)
         remove.assert_called_once_with(report_path)
         self.assertIn(str(report_path), output.getvalue())
 
@@ -133,5 +133,26 @@
         index_files.assert_not_called()
 
 
+
+class AutomationFlagTests(unittest.TestCase):
+    def test_yes_and_prune_missing_skip_confirmation(self):
+        files = ["/tmp/notes.md"]
+        report_path = Path("/tmp/simple-rag-index-test.txt")
+        with mock.patch.object(
+            build_database, "discover_files", return_value=files
+        ), mock.patch.object(
+            build_database, "confirm_indexing"
+        ) as confirm, mock.patch.object(
+            build_database, "create_index_report", return_value=report_path
+        ), mock.patch.object(
+            build_database, "remove_index_report"
+        ), mock.patch.object(
+            build_database, "index_files"
+        ) as index_files, redirect_stdout(io.StringIO()):
+            build_database.main(["--yes", "--prune-missing"])
+        confirm.assert_not_called()
+        index_files.assert_called_once_with(files, prune_missing_files=True)
+
+
 if __name__ == "__main__":
     unittest.main()

--- a/tests/test_indexer.py
+++ b/tests/test_indexer.py
@@ -80,5 +80,29 @@
         self.assertNotEqual(base, changed)
 
 
+
+class PortablePathTests(unittest.TestCase):
+    def test_prune_missing_only_deletes_configured_roots(self):
+        fake_collection = mock.Mock()
+        fake_collection.get.return_value = {
+            "ids": ["keep", "gone", "other"],
+            "metadatas": [
+                {"path": "dataset/notes/a.md"},
+                {"path": "dataset/notes/gone.md"},
+                {"path": "Documents/notes/a.md"},
+            ],
+        }
+        with mock.patch.object(indexer, "collection", fake_collection), \
+                mock.patch.object(
+                    indexer, "SCAN_ROOTS",
+                    [{"name": "dataset", "path": "/content/dataset"}],
+                ), mock.patch.object(
+                    indexer, "logical_path", return_value="dataset/notes/a.md"
+                ):
+            deleted = indexer.prune_missing(["/content/dataset/notes/a.md"])
+        self.assertEqual(deleted, 1)
+        fake_collection.delete.assert_called_once_with(ids=["gone"])
+
+
 if __name__ == "__main__":
     unittest.main()
````

## Appendix B: new file `colab_index.py` (exact prepared code)

```python
"""Automatic Google Colab indexing for local-rag.

Run this from a Colab notebook after cloning the repository. It prepares the
environment, unpacks an uploaded dataset, generates a Colab-specific
``config.toml``, starts Ollama, runs the existing indexer, and packages the
resulting ``chroma_db`` for download or Google Drive persistence.

Only the Python standard library is used here, so this script can run before
the project dependencies have been installed.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_DATASET_DIR = Path("/content/dataset")
DEFAULT_RESULTS_ZIP = Path("/content/local-rag-results.zip")
OLLAMA_TAGS_URL = "http://127.0.0.1:11434/api/tags"
OLLAMA_INSTALL_URL = "https://" + "ollama" + ".com/install.sh"


def run(command, *, cwd=PROJECT_DIR, check=True, env=None):
    print("+", " ".join(str(part) for part in command), flush=True)
    return subprocess.run(
        [str(part) for part in command],
        cwd=str(cwd),
        check=check,
        env=env,
    )


def safe_extract_zip(zip_path, destination):
    """Extract a zip without allowing paths outside ``destination``."""

    zip_path = Path(zip_path)
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    destination_root = destination.resolve()

    with zipfile.ZipFile(zip_path) as archive:
        for member in archive.infolist():
            target = (destination / member.filename).resolve()
            if destination_root != target and destination_root not in target.parents:
                raise ValueError(f"Unsafe path in zip file: {member.filename}")
        archive.extractall(destination)

    return destination


def find_dataset_root(extracted_dir):
    """Flatten the common ``dataset.zip`` containing one top-level folder."""

    extracted_dir = Path(extracted_dir)
    entries = [entry for entry in extracted_dir.iterdir() if entry.name != "__MACOSX"]
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0]
    return extracted_dir


def prepare_dataset(dataset_zip, dataset_dir):
    dataset_dir = Path(dataset_dir)
    if dataset_dir.exists():
        shutil.rmtree(dataset_dir)
    safe_extract_zip(dataset_zip, dataset_dir)
    return find_dataset_root(dataset_dir)


def render_config(
    example_text,
    dataset_dir,
    *,
    root_name="dataset",
    batch_size=128,
    embedding_model=None,
    chat_model=None,
):
    """Create a Colab config from config.example.toml without editing code."""

    scan_dirs = (
        "scan_dirs = [\n"
        f'    {{ name = {json.dumps(root_name)}, '
        f"path = {json.dumps(str(dataset_dir))} }}\n"
        "]"
    )
    text, replacements = re.subn(
        r"(?ms)^scan_dirs\s*=\s*\[.*?^\]",
        scan_dirs,
        example_text,
        count=1,
    )
    if replacements != 1:
        raise ValueError("Could not find scan_dirs in config.example.toml")

    if batch_size is not None:
        text = re.sub(
            r"(?m)^batch_size\s*=.*$",
            f"batch_size = {int(batch_size)}",
            text,
            count=1,
        )
    if embedding_model:
        text = re.sub(
            r"(?m)^embedding\s*=.*$",
            f"embedding = {json.dumps(embedding_model)}",
            text,
            count=1,
        )
    if chat_model:
        text = re.sub(
            r"(?m)^chat\s*=.*$",
            f"chat = {json.dumps(chat_model)}",
            text,
            count=1,
        )
    return text


def write_config(dataset_dir, args):
    example = (PROJECT_DIR / "config.example.toml").read_text(encoding="utf-8")
    config_text = render_config(
        example,
        dataset_dir,
        root_name=args.root_name,
        batch_size=args.batch_size,
        embedding_model=args.embedding_model,
        chat_model=args.chat_model,
    )
    config_path = PROJECT_DIR / "config.toml"
    config_path.write_text(config_text, encoding="utf-8")
    return tomllib.loads(config_text)


def ensure_uv():
    uv = shutil.which("uv")
    if uv:
        return uv
    run([sys.executable, "-m", "pip", "install", "-q", "uv"], cwd=Path.cwd())
    uv = shutil.which("uv")
    if not uv:
        raise RuntimeError("uv was installed but is not on PATH")
    return uv


def sync_dependencies(uv):
    run([uv, "sync", "--python", "3.11"])


def ollama_is_running():
    try:
        with urllib.request.urlopen(OLLAMA_TAGS_URL, timeout=2) as response:
            return response.status == 200
    except (OSError, urllib.error.URLError):
        return False


def ensure_ollama(models, *, install=True):
    ollama = shutil.which("ollama")
    if not ollama and install:
        print("Installing Ollama...")
        subprocess.run(
            f"curl -fsSL {OLLAMA_INSTALL_URL} | sh",
            shell=True,
            check=True,
        )
        ollama = shutil.which("ollama")
    if not ollama:
        raise RuntimeError("Ollama is not installed")

    if not ollama_is_running():
        log_path = Path("/content/ollama.log") if Path("/content").exists() else PROJECT_DIR / "ollama.log"
        print(f"Starting Ollama (log: {log_path})...")
        with open(log_path, "ab") as log:
            subprocess.Popen(
                [ollama, "serve"],
                cwd=str(PROJECT_DIR),
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if ollama_is_running():
                break
            time.sleep(1)
        else:
            raise RuntimeError(f"Ollama did not start; see {log_path}")

    for model in models:
        if model:
            run([ollama, "pull", model])
    return ollama


def restore_results(drive_dir):
    if not drive_dir:
        return False
    archive = Path(drive_dir) / "local-rag-results.zip"
    if not archive.is_file():
        print(f"No previous results archive in Drive: {archive}")
        return False

    print(f"Restoring previous index from {archive}")
    restore_dir = PROJECT_DIR / ".colab-restore"
    if restore_dir.exists():
        shutil.rmtree(restore_dir)
    safe_extract_zip(archive, restore_dir)
    restored_db = restore_dir / "chroma_db"
    if not restored_db.is_dir():
        raise RuntimeError(f"{archive} does not contain chroma_db/")
    current_db = PROJECT_DIR / "chroma_db"
    if current_db.exists():
        shutil.rmtree(current_db)
    shutil.move(str(restored_db), str(current_db))
    shutil.rmtree(restore_dir)
    return True


def package_results(results_zip=DEFAULT_RESULTS_ZIP, drive_dir=None):
    results_zip = Path(results_zip)
    results_zip.parent.mkdir(parents=True, exist_ok=True)
    if results_zip.exists():
        results_zip.unlink()

    with zipfile.ZipFile(results_zip, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        db_dir = PROJECT_DIR / "chroma_db"
        if not db_dir.is_dir():
            raise RuntimeError("Indexing finished but chroma_db/ was not created")
        for path in sorted(db_dir.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(PROJECT_DIR))
        config_path = PROJECT_DIR / "config.toml"
        if config_path.is_file():
            archive.write(config_path, "config.toml")

    print(f"Results archive: {results_zip} ({results_zip.stat().st_size} bytes)")
    if drive_dir:
        drive_dir = Path(drive_dir)
        drive_dir.mkdir(parents=True, exist_ok=True)
        destination = drive_dir / "local-rag-results.zip"
        shutil.copy2(results_zip, destination)
        print(f"Saved results to Drive: {destination}")
    return results_zip


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Automatically index an uploaded dataset on Google Colab."
    )
    parser.add_argument("--dataset-zip", type=Path, help="uploaded dataset .zip")
    parser.add_argument(
        "--dataset-dir",
        type=Path,
        default=DEFAULT_DATASET_DIR,
        help="where to unpack/find the dataset (default: /content/dataset)",
    )
    parser.add_argument(
        "--drive-dir",
        type=Path,
        help="Google Drive folder for dataset.zip and local-rag-results.zip",
    )
    parser.add_argument("--root-name", default="dataset")
    parser.add_argument("--batch-size", type=int, default=128)
    parser.add_argument("--embedding-model")
    parser.add_argument("--chat-model")
    parser.add_argument(
        "--with-chat-model",
        action="store_true",
        help="also pull the chat model so main.py can answer in Colab",
    )
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="ignore/delete any previous chroma_db and index from scratch",
    )
    parser.add_argument(
        "--no-prune",
        action="store_true",
        help="do not delete chunks for files missing from the dataset snapshot",
    )
    parser.add_argument("--skip-uv-sync", action="store_true")
    parser.add_argument("--skip-ollama-install", action="store_true")
    parser.add_argument("--results-zip", type=Path, default=DEFAULT_RESULTS_ZIP)
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    started = time.monotonic()

    dataset_zip = args.dataset_zip
    if dataset_zip is None and args.drive_dir:
        candidate = args.drive_dir / "dataset.zip"
        if candidate.is_file():
            dataset_zip = candidate

    if dataset_zip is not None:
        if not dataset_zip.is_file():
            raise SystemExit(f"Dataset zip not found: {dataset_zip}")
        dataset_root = prepare_dataset(dataset_zip, args.dataset_dir)
    elif args.dataset_dir.is_dir():
        dataset_root = find_dataset_root(args.dataset_dir)
    else:
        raise SystemExit(
            "No dataset found. Upload dataset.zip first or pass --dataset-zip."
        )

    print(f"Dataset root: {dataset_root}")
    config = write_config(dataset_root, args)

    uv = ensure_uv()
    if not args.skip_uv_sync:
        sync_dependencies(uv)

    if args.fresh:
        db_dir = PROJECT_DIR / "chroma_db"
        if db_dir.exists():
            shutil.rmtree(db_dir)
    elif not (PROJECT_DIR / "chroma_db").exists():
        restore_results(args.drive_dir)

    models = [config["models"]["embedding"]]
    if args.with_chat_model:
        models.append(config["models"]["chat"])
    ensure_ollama(models, install=not args.skip_ollama_install)

    command = [uv, "run", "python", "build_database.py", "--yes"]
    if not args.no_prune:
        command.append("--prune-missing")
    run(command)

    package_results(args.results_zip, drive_dir=args.drive_dir)
    print(f"Colab indexing finished in {time.monotonic() - started:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

## Appendix C: new file `colab_index.ipynb` (exact prepared notebook)

```json
{
 "cells": [
  {
   "cell_type": "markdown",
   "metadata": {},
   "source": [
    "# local-rag: automatic Colab indexing\n",
    "\n",
    "Run all cells. Upload `dataset.zip` when asked, or enable Drive persistence below. The notebook clones/pulls the repo, installs dependencies and Ollama, generates `config.toml`, indexes with the existing code, and downloads `local-rag-results.zip`.\n"
   ]
  },
  {
   "cell_type": "code",
   "execution_count": null,
   "metadata": {},
   "outputs": [],
   "source": [
    "# Settings\n",
    "USE_DRIVE = False          # keep dataset.zip + previous index in Google Drive\n",
    "FRESH_INDEX = False        # True = ignore previous chroma_db and rebuild\n",
    "WITH_CHAT_MODEL = False    # True = also pull chat model for main.py\n",
    "DOWNLOAD_RESULTS = True\n",
    "DRIVE_DIR = \"/content/drive/MyDrive/local-rag-colab\"\n"
   ]
  },
  {
   "cell_type": "code",
   "execution_count": null,
   "metadata": {},
   "outputs": [],
   "source": [
    "import os, subprocess\n",
    "from pathlib import Path\n",
    "\n",
    "repo = Path(\"/content/local-rag\")\n",
    "if repo.exists():\n",
    "    subprocess.run([\"git\", \"-C\", str(repo), \"pull\", \"--ff-only\"], check=True)\n",
    "else:\n",
    "    subprocess.run([\"git\", \"clone\", \"https://github.com/Jedimig08/local-rag.git\", str(repo)], check=True)\n",
    "os.chdir(repo)\n",
    "print(\"Working directory:\", Path.cwd())\n"
   ]
  },
  {
   "cell_type": "code",
   "execution_count": null,
   "metadata": {},
   "outputs": [],
   "source": [
    "from pathlib import Path\n",
    "\n",
    "drive_dir = Path(DRIVE_DIR)\n",
    "if USE_DRIVE:\n",
    "    from google.colab import drive\n",
    "    drive.mount(\"/content/drive\")\n",
    "    drive_dir.mkdir(parents=True, exist_ok=True)\n",
    "\n",
    "dataset_zip = Path(\"/content/dataset.zip\")\n",
    "if USE_DRIVE and (drive_dir / \"dataset.zip\").exists():\n",
    "    dataset_zip = drive_dir / \"dataset.zip\"\n",
    "elif not dataset_zip.exists():\n",
    "    from google.colab import files\n",
    "    uploaded = files.upload()  # choose dataset.zip\n",
    "    # files.upload() saves into the current directory (/content/local-rag)\n",
    "    uploaded_zip = Path.cwd() / \"dataset.zip\"\n",
    "    if uploaded_zip.exists():\n",
    "        uploaded_zip.replace(dataset_zip)\n",
    "print(\"Dataset zip:\", dataset_zip)\n"
   ]
  },
  {
   "cell_type": "code",
   "execution_count": null,
   "metadata": {},
   "outputs": [],
   "source": [
    "import subprocess, sys\n",
    "\n",
    "command = [sys.executable, \"colab_index.py\", \"--dataset-zip\", str(dataset_zip)]\n",
    "if USE_DRIVE:\n",
    "    command += [\"--drive-dir\", DRIVE_DIR]\n",
    "if FRESH_INDEX:\n",
    "    command.append(\"--fresh\")\n",
    "if WITH_CHAT_MODEL:\n",
    "    command.append(\"--with-chat-model\")\n",
    "subprocess.run(command, check=True)\n"
   ]
  },
  {
   "cell_type": "code",
   "execution_count": null,
   "metadata": {},
   "outputs": [],
   "source": [
    "# Optional: ask one question in Colab (needs WITH_CHAT_MODEL = True above)\n",
    "# !printf 'What is this dataset about?\\n' | uv run python main.py\n"
   ]
  },
  {
   "cell_type": "code",
   "execution_count": null,
   "metadata": {},
   "outputs": [],
   "source": [
    "if DOWNLOAD_RESULTS:\n",
    "    from google.colab import files\n",
    "    files.download(\"/content/local-rag-results.zip\")\n"
   ]
  }
 ],
 "metadata": {
  "kernelspec": {
   "display_name": "Python 3",
   "language": "python",
   "name": "python3"
  },
  "language_info": {
   "name": "python"
  }
 },
 "nbformat": 4,
 "nbformat_minor": 5
}
```

## Appendix D: new file `tests/test_colab_index.py` (exact prepared tests)

```python
import tempfile
import tomllib
import unittest
import zipfile
from pathlib import Path

import colab_index
import config
import dataset


class ScanRootTests(unittest.TestCase):
    def test_named_and_plain_scan_roots(self):
        roots = config.parse_scan_roots([
            {"name": "dataset", "path": "/content/dataset"},
            "~/Documents",
            "/tmp/data",
            "/var/data",
        ])
        self.assertEqual(
            [root["name"] for root in roots],
            ["dataset", "Documents", "data", "data-2"],
        )

    def test_logical_path_is_machine_independent(self):
        colab = dataset.logical_path(
            "/content/dataset/notes/a.md",
            roots=[{"name": "dataset", "path": Path("/content/dataset")}],
        )
        surface = dataset.logical_path(
            "/home/user/Data/notes/a.md",
            roots=[{"name": "dataset", "path": Path("/home/user/Data")}],
        )
        self.assertEqual(colab, "dataset/notes/a.md")
        self.assertEqual(colab, surface)


class ColabIndexTests(unittest.TestCase):
    def test_render_config_points_at_uploaded_dataset(self):
        example = (colab_index.PROJECT_DIR / "config.example.toml").read_text(
            encoding="utf-8"
        )
        rendered = colab_index.render_config(
            example, Path("/content/dataset"), batch_size=256
        )
        parsed = tomllib.loads(rendered)
        self.assertEqual(
            parsed["scan_dirs"],
            [{"name": "dataset", "path": "/content/dataset"}],
        )
        self.assertEqual(parsed["indexing"]["batch_size"], 256)

    def test_prepare_dataset_flattens_one_top_level_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            archive = tmp / "dataset.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("my-data/notes/a.md", "hello")
            root = colab_index.prepare_dataset(archive, tmp / "dataset")
            self.assertEqual(root, tmp / "dataset" / "my-data")
            self.assertTrue((root / "notes" / "a.md").is_file())

    def test_safe_extract_rejects_zip_slip(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            archive = tmp / "bad.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("../evil.txt", "no")
            with self.assertRaises(ValueError):
                colab_index.safe_extract_zip(archive, tmp / "out")


if __name__ == "__main__":
    unittest.main()
```

## Appendix E: v1 notebook `colab_drive_folder.ipynb` (exact prepared notebook)

```json
{
 "cells": [
  {
   "cell_type": "markdown",
   "metadata": {},
   "source": [
    "# local-rag: Colab indexing from a Google Drive folder\n",
    "\n",
    "Put the text dataset in `MyDrive/local-rag-colab/dataset/`, then Run all. The notebook copies it into Colab, indexes with the existing local-rag code, and saves `local-rag-results.zip` back to Drive.\n"
   ]
  },
  {
   "cell_type": "code",
   "execution_count": null,
   "metadata": {},
   "outputs": [],
   "source": [
    "# Settings\n",
    "DRIVE_DIR = \"/content/drive/MyDrive/local-rag-colab\"\n",
    "DATASET_DIR = f\"{DRIVE_DIR}/dataset\"          # normal folder of .txt files\n",
    "RESULTS_ZIP = f\"{DRIVE_DIR}/local-rag-results.zip\"\n",
    "FRESH_INDEX = False        # True = ignore previous results and rebuild\n",
    "WITH_CHAT_MODEL = False    # True = also pull chat model for main.py\n",
    "DOWNLOAD_RESULTS = True    # also download the results zip in the browser\n"
   ]
  },
  {
   "cell_type": "code",
   "execution_count": null,
   "metadata": {},
   "outputs": [],
   "source": [
    "from pathlib import Path\n",
    "from google.colab import drive\n",
    "\n",
    "drive.mount(\"/content/drive\")\n",
    "drive_dir = Path(DRIVE_DIR)\n",
    "dataset_dir = Path(DATASET_DIR)\n",
    "drive_dir.mkdir(parents=True, exist_ok=True)\n",
    "if not dataset_dir.is_dir():\n",
    "    raise FileNotFoundError(f\"Dataset folder not found: {dataset_dir}\")\n",
    "files = [p for p in dataset_dir.rglob(\"*\") if p.is_file()]\n",
    "print(f\"Dataset: {len(files)} files, {sum(p.stat().st_size for p in files)/1e6:.1f} MB\")\n"
   ]
  },
  {
   "cell_type": "code",
   "execution_count": null,
   "metadata": {},
   "outputs": [],
   "source": [
    "import os, subprocess, sys\n",
    "from pathlib import Path\n",
    "\n",
    "repo = Path(\"/content/local-rag\")\n",
    "if repo.exists():\n",
    "    subprocess.run([\"git\", \"-C\", str(repo), \"pull\", \"--ff-only\"], check=True)\n",
    "else:\n",
    "    subprocess.run([\"git\", \"clone\", \"https://github.com/Jedimig08/local-rag.git\", str(repo)], check=True)\n",
    "os.chdir(repo)\n",
    "subprocess.run([sys.executable, \"-m\", \"pip\", \"install\", \"-q\", \"uv\"], check=True)\n",
    "subprocess.run([\"uv\", \"sync\", \"--python\", \"3.11\"], check=True)\n",
    "print(\"Repo ready:\", repo)\n"
   ]
  },
  {
   "cell_type": "code",
   "execution_count": null,
   "metadata": {},
   "outputs": [],
   "source": [
    "import re, shutil, zipfile\n",
    "from pathlib import Path\n",
    "\n",
    "# Copy the Drive folder to Colab local disk; do not index through Drive mount.\n",
    "local_dataset = Path(\"/content/dataset\")\n",
    "if local_dataset.exists():\n",
    "    shutil.rmtree(local_dataset)\n",
    "shutil.copytree(DATASET_DIR, local_dataset)\n",
    "print(\"Copied dataset to\", local_dataset)\n",
    "\n",
    "# Restore previous index for incremental indexing, unless rebuilding fresh.\n",
    "db_dir = Path.cwd() / \"chroma_db\"\n",
    "if FRESH_INDEX and db_dir.exists():\n",
    "    shutil.rmtree(db_dir)\n",
    "results_zip = Path(RESULTS_ZIP)\n",
    "if not FRESH_INDEX and not db_dir.exists() and results_zip.is_file():\n",
    "    with zipfile.ZipFile(results_zip) as archive:\n",
    "        archive.extractall(Path.cwd())\n",
    "    print(\"Restored previous chroma_db from Drive\")\n",
    "\n",
    "# Generate Colab config from the example; no code changes.\n",
    "example = Path(\"config.example.toml\").read_text(encoding=\"utf-8\")\n",
    "config = re.sub(r\"(?ms)^scan_dirs\\s*=\\s*\\[.*?^\\]\", 'scan_dirs = [\"/content/dataset\"]', example, count=1)\n",
    "config = re.sub(r\"(?m)^batch_size\\s*=.*$\", \"batch_size = 128\", config, count=1)\n",
    "Path(\"config.toml\").write_text(config, encoding=\"utf-8\")\n",
    "print(\"Wrote config.toml\")\n"
   ]
  },
  {
   "cell_type": "code",
   "execution_count": null,
   "metadata": {},
   "outputs": [],
   "source": [
    "import subprocess, time, urllib.request\n",
    "\n",
    "install_url = \"https://\" + \"ollama\" + \".com/install.sh\"\n",
    "subprocess.run(f\"curl -fsSL {install_url} | sh\", shell=True, check=True)\n",
    "subprocess.Popen([\"ollama\", \"serve\"], stdout=open(\"/content/ollama.log\", \"ab\"), stderr=subprocess.STDOUT)\n",
    "for _ in range(60):\n",
    "    try:\n",
    "        urllib.request.urlopen(\"http://127.0.0.1:11434/api/tags\", timeout=2)\n",
    "        break\n",
    "    except Exception:\n",
    "        time.sleep(1)\n",
    "else:\n",
    "    raise RuntimeError(\"Ollama did not start; see /content/ollama.log\")\n",
    "subprocess.run([\"ollama\", \"pull\", \"all-minilm\"], check=True)\n",
    "if WITH_CHAT_MODEL:\n",
    "    subprocess.run([\"ollama\", \"pull\", \"hf.co/bartowski/Llama-3.2-1B-Instruct-GGUF:latest\"], check=True)\n",
    "print(\"Ollama ready\")\n"
   ]
  },
  {
   "cell_type": "code",
   "execution_count": null,
   "metadata": {},
   "outputs": [],
   "source": [
    "import subprocess\n",
    "\n",
    "# Existing indexer; printf answers its confirmation prompt.\n",
    "subprocess.run(\"printf 'y\\n' | uv run python build_database.py\", shell=True, check=True)\n"
   ]
  },
  {
   "cell_type": "code",
   "execution_count": null,
   "metadata": {},
   "outputs": [],
   "source": [
    "import shutil, zipfile\n",
    "from pathlib import Path\n",
    "\n",
    "results_zip = Path(\"/content/local-rag-results.zip\")\n",
    "if results_zip.exists():\n",
    "    results_zip.unlink()\n",
    "with zipfile.ZipFile(results_zip, \"w\", compression=zipfile.ZIP_DEFLATED) as archive:\n",
    "    for path in sorted(Path(\"chroma_db\").rglob(\"*\")):\n",
    "        if path.is_file():\n",
    "            archive.write(path, path.relative_to(Path.cwd()))\n",
    "    archive.write(\"config.toml\", \"config.toml\")\n",
    "shutil.copy2(results_zip, RESULTS_ZIP)\n",
    "print(f\"Saved {RESULTS_ZIP} ({results_zip.stat().st_size/1e6:.1f} MB)\")\n",
    "if DOWNLOAD_RESULTS:\n",
    "    from google.colab import files\n",
    "    files.download(str(results_zip))\n"
   ]
  },
  {
   "cell_type": "markdown",
   "metadata": {},
   "source": [
    "## Optional: ask one question in Colab\n",
    "\n",
    "Set `WITH_CHAT_MODEL = True` in the settings cell and rerun from the Ollama cell, then uncomment the next cell.\n"
   ]
  },
  {
   "cell_type": "code",
   "execution_count": null,
   "metadata": {},
   "outputs": [],
   "source": [
    "# !printf 'What is this dataset about?\\n' | uv run python main.py\n"
   ]
  }
 ],
 "metadata": {
  "kernelspec": {
   "display_name": "Python 3",
   "language": "python",
   "name": "python3"
  },
  "language_info": {
   "name": "python"
  }
 },
 "nbformat": 4,
 "nbformat_minor": 5
}
```

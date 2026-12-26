# local-rag

A local-first retrieval-augmented generation (RAG) system for asking
questions over a personal document collection without sending the corpus to a
cloud LLM. It discovers and filters files, extracts text from common document
formats, generates embeddings with a local Ollama model, stores them in
ChromaDB, and answers with source citations.

The project is designed for modest hardware — an 8 GB, CPU-only laptop — so
indexing cost, query latency, and incremental updates are treated as design
constraints rather than afterthoughts. Optional Google Colab indexing is
included for development runs that would otherwise tie up the local machine.

```text
files -> discovery/filtering -> extraction -> chunking -> Ollama embeddings
      -> ChromaDB -> cited retrieval -> local chat model
```

Plain vector RAG answers specific questions well but not global questions about
the whole corpus. The next layer — corpus statistics, cluster cards, and
query routing — is designed in [PLAN.md](PLAN.md); see
[Status and design](#status-and-design).

## Features

- Two-phase discovery that prunes cache, toolchain, hidden, and log directories
  before reading any files.
- Content filtering: log detection, generated/legal filename patterns, minimum
  file size, and UTF-8 readability checks.
- Incremental indexing with stable chunk IDs: unchanged files are skipped and
  obsolete chunks are deleted.
- Batched Ollama embeddings with progress reporting in chunks/s and a best-fit
  B/s, KB/s, MB/s, or GB/s rate.
- Standalone export to a USB drive or local directory with resume support and a
  dry-run mode.
- Central `config.toml` for scan directories, models, database, indexing, RAG
  limits, and extraction formats (see `config.example.toml`).
- Document extraction for text, HTML, XML, PDF, DOCX, ODT, and RTF, with
  explicitly configured, allowlisted SQLite extraction disabled by default.
- Retrieval keeps source metadata and the chat model cites claims as `[S1]`,
  `[S2]`, etc.
- Optional Colab indexing with Drive restore/save, prune safety limits, and
  atomic result replacement.
- Stdlib unit tests for filters, extraction, indexing, Colab automation, main
  wiring, and export destinations.

## Set up a new computer

Clone the repository:

```bash
git clone https://github.com/Jedimig08/local-rag.git
cd local-rag
```

Run the setup script:

```bash
bash setup.sh
```

The setup script:

- Installs `uv` if it is not already available.
- Uses `uv` to install Python 3.11.
- Creates `.venv`.
- Installs dependencies from `pyproject.toml`.
- Creates `uv.lock`.
- Creates `config.toml` from `config.example.toml` if it does not already exist.

The setup script does not install Ollama.

## Configure which directories to scan

`config.toml` is local, ignored by Git, and is not overwritten by `setup.sh`.
It centralizes scan directories, models, database settings, indexing parameters,
and RAG limits:

```toml
scan_dirs = [
    { name = "Documents", path = "~/Documents" },
    { name = "Desktop", path = "~/Desktop" },
    { name = "Downloads", path = "~/Downloads" }
]
exclude_patterns = [
    "**/app/src/main/assets/**",
    "**/gradle/**"
]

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

[extraction]
enabled_formats = [
    "text",
    "html",
    "xml",
    "pdf",
    "docx",
    "odt",
    "rtf"
]

[extraction.sqlite]
enabled = false
max_rows_per_table = 10000

# [[extraction.sqlite.databases]]
# path = "~/Notes/notes.sqlite"
# tables = ["notes"]
# columns = ["title", "body"]
```

`~` scans the entire home directory, including config and toolchain folders;
the filters described below remove the useless files. Narrow `scan_dirs` to
speed up the scan.

Each entry may be a plain path or a named root. Plain paths keep the folder
name as their logical root. Named roots make the logical path stable across
machines, for example `{ name = "dataset", path = "/content/dataset" }`
maps `/content/dataset/notes/a.md` to `dataset/notes/a.md`. Use the same root
name in the local and Colab configs so incremental indexing matches.

`exclude_patterns` uses glob patterns matched against absolute paths. Patterns
ending in `/**` also match the directory itself, so they can prune whole
subtrees. Use path patterns for project-specific generated or asset directories
instead of globally excluding common directory names.

Filtering is controlled by constants at the top of `dataset.py`:

| Setting | Effect |
| --- | --- |
| `PERSONAL_EXTENSIONS` | Only these text/document extensions are candidates. |
| `ALLOWED_HIDDEN_DIRS` | Dot-directories to keep; empty by default, so all hidden dirs are skipped. |
| `CACHE_TOOLCHAIN_DIRS` | Directory names pruned anywhere in the tree (`.git`, `.venv`, `node_modules`, `Android`, `Sdk`, `docs`, `html`, `examples`, `vendor`, `chroma_db`, …). |
| `TOOLCHAIN_DIR_PREFIXES` | Name prefixes pruned as toolchains (`esp-idf`). |
| `LOG_DIRS` | Directory names pruned as log folders (`log`, `logs`, `logging`). |
| `JUNK_FILENAME_PATTERN` | Filename patterns skipped: licenses/notices, `CMakeLists.txt`, Android resource XML, generated JS/HTML, `keywords.txt`, CI/YAML metadata, etc. |
| `exclude_patterns` | Absolute-path glob patterns pruned during discovery, for example Android assets and Gradle metadata. |

## How the code works

### Discovery and filtering — `dataset.py`

`discover_files()` runs in two phases:

1. **Discover** — walks every directory in `SCAN_DIRS` with `os.walk`. It prunes
   symlinked directories, this project's own directory, hidden directories,
   cache/toolchain directories, and log directories. For each file it skips
   symlinks and non-files, unsupported extensions, junk filenames, log files,
   and empty files. Absolute paths and total size are collected.
2. **Check** — `is_readable()` runs the configured format extractor, rejects
   empty extracted text and invalid documents, then the survivors are
   deduplicated, sorted, and returned. Short personal notes are retained.

Log detection works three ways: filenames matching `.log` or `_log`/`-log`,
directories named `log`/`logs`/`logging`, and a 64 KB content sample. Content is
treated as a log when it has at least 3 timestamped lines, or at least 2
timestamped lines plus 2 level words, or at least 3 lines starting with a level
token such as `[INFO]`, or a timestamp plus 3 stack-trace lines. Level words in
ordinary prose no longer make a personal note look like a log.

The scan prints a report with file counts, skip counters for every filter, and
the total size scanned versus the size selected. No manifest file is written.
`load_file()` reads one selected file and returns its name, path, extracted
content, extractor name/version, and a SHA-256 hash of the raw bytes for the
indexer.

### Document extraction — `extraction.py`

`extraction.py` dispatches by file extension:

| Formats | Extraction behavior |
| --- | --- |
| TXT, MD, JSON, JSONL, CSV, YAML, TOML, Python, JS, TS, Shell, SQL | UTF-8 text with BOM support. |
| HTML | Visible text; scripts and styles are ignored. |
| XML | Text nodes with markup removed. |
| PDF | Text from each page using `pypdf`. |
| DOCX | Paragraph and table text using `python-docx`. |
| ODT | Text using `odfpy`. |
| RTF | Text using `striprtf`. |
| SQLite | Disabled by default; requires an exact database path, table allowlist, and column allowlist. |

The `extraction.enabled_formats` list controls which extractors are active.
SQLite extraction is intentionally separate: configure an exact database path
and the tables/columns to read under `extraction.sqlite.databases`. Arbitrary
database paths, tables, columns, queries, and BLOB values are rejected.
`max_rows_per_table` caps each table query.

### Indexing — `indexer.py`

- `indexing.chunk_size = 1200` characters with
  `indexing.chunk_overlap = 150` (a 1050-character
  step).
- `make_chunk_id()` hashes the path, file hash, embedding model, chunk size,
  overlap, extractor name/version, and chunk index, so extraction changes
  trigger re-indexing.
- `index_file()` compares the expected IDs with the stored IDs for that path.
  If they match, the file is unchanged; otherwise embeddings are generated by
  Ollama in batches of `indexing.batch_size = 32` and upserted into ChromaDB with
  filename, path, file hash, and chunk index metadata. Obsolete chunks are
  deleted.
- `index_files()` estimates total chunks from file sizes and drives the progress
  bar. Alongside tqdm's chunks/s it shows a `rate=` value in the best-fit unit
  (B/s, KB/s, MB/s, GB/s), plus `indexed`, `unchanged`, and `failed` counters,
  and prints an average rate at the end.

### Database — `database.py`

Creates a persistent ChromaDB client at `database.path` and opens the
`database.collection` collection with cosine distance. It prints the stored
chunk count and database location when imported.

### Entry points — `build_database.py` and `main.py`

`build_database.py` is the indexing entry point: it calls `discover_files()`,
stops if nothing was found, then calls `index_files(files)`. Discovery and
indexing are separate steps, so running discovery on its own is possible by
calling `discover_files()` directly.

`main.py` is the question-answering entry point. Its interactive retrieval flow
keeps each Chroma result's chunk ID, text, filename, original path, chunk
index, and similarity. It assigns source references such as
`[S1] Documents/notes.md, chunk 12` and asks the chat model to cite claims with
those references.

## Install and start Ollama

Install Ollama:

```bash
curl -fsSL https://ollama.com/install.sh | sh
```

Start the Ollama server:

```bash
ollama serve
```

In another terminal, download the embedding model used by the code:

```bash
ollama pull all-minilm
```

Ollama must be running before indexing or question answering is started. Also
pull the chat model configured in `models.chat`. If you change
`models.embedding`, pull that model too and rebuild the index, because the
model name is part of every chunk ID.

## Run the project

Index the dataset:

```bash
uv run python build_database.py
```

Ask questions:

```bash
uv run python main.py
```

Or use the environment directly (`.venv/bin/python build_database.py` /
`.venv/bin/python main.py`), or activate it first with
`source .venv/bin/activate`.

Deleting `chroma_db/` wipes the database; the next run recreates it empty.

## Run indexing on Colab

The repository includes `colab_index.ipynb` and its stdlib-only
`colab_index.py` runner. Create this Drive layout:

```text
MyDrive/local-rag-colab/
    dataset/                  # .txt and other supported files
    local-rag-results.zip     # previous/finished index
```

Open `colab_index.ipynb` in Colab, set the four settings in the first cell,
and press **Run all**. The runner copies the dataset to local Colab disk,
restores the previous result when available, runs the indexer, and saves
`local-rag-results.zip` back to Drive. It also downloads the zip when
`DOWNLOAD_RESULTS` is true.

On your local machine, replace `chroma_db/` from the downloaded zip without
overwriting your local `config.toml`:

```bash
cd /path/to/local-rag
mkdir -p .restore-tmp
unzip -o ~/Downloads/local-rag-results.zip "chroma_db/*" -d .restore-tmp
test -d .restore-tmp/chroma_db
mv chroma_db chroma_db.backup  # if an existing index is present
mv .restore-tmp/chroma_db ./chroma_db
rmdir .restore-tmp
```

Then query the index with `uv run python main.py`. You only need to set the
local `scan_dirs` root name to `dataset` in `config.toml` if you also run
`build_database.py` locally against the same files (so incremental indexing
and citations match):

```toml
scan_dirs = [
    { name = "dataset", path = "/path/to/your/dataset" }
]
```

Set `FRESH_INDEX = True` after changing the embedding model or chunking.
Set `WITH_CHAT_MODEL = True` only when `main.py` needs the chat model pulled
on Colab.

## Export the dataset — `export.py`

`export.py` runs the same discovery filters and copies the selected files. It
does not create embeddings, start Ollama, or touch ChromaDB.

To a USB drive, auto-detected from mounted filesystems (`lsblk` USB transport
and the usual `/run/media` and `/media` locations):

```bash
.venv/bin/python export.py
```

When more than one drive is mounted, choose one explicitly; `--usb` with no
value still auto-detects:

```bash
.venv/bin/python export.py --usb /run/media/$USER/USB
```

To a local directory (created if it does not exist):

```bash
.venv/bin/python export.py --dir /path/to/export
```

USB exports go into `rag-dataset/` on the drive; local exports go directly into
the chosen directory. Directory structure is preserved relative to the home
directory, for example `Documents/notes.md`. Files already present with the
same size and modification time are skipped, so exports can be resumed.
`--dry-run` discovers and reports the files without copying them. If the
destination is inside a scanned directory, a warning is printed because later
scans may include the exported copies.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests
```

- `test_dataset_filters.py` — directory, filename, size, and log filtering,
  including an end-to-end discovery test.
- `test_indexer.py` — rate formatting and progress postfix reporting.
- `test_extraction.py` — format extraction, including allowlisted SQLite.
- `test_build_database.py` — indexing entry point wiring.
- `test_config.py` — named and plain scan-root parsing.
- `test_colab_index.py` — Colab config, dataset-copy and zip safety, and
  automation flags.
- `test_main.py` — question-answering wiring and source references.
- `test_export.py` — USB detection, destination selection, copying, resume, and
  dry-run behavior.
- `benchmark_concurrency.py` — manual benchmark helper (not part of the test
  suite).

## Update the environment

After changing `pyproject.toml`, run:

```bash
bash setup.sh
```

This synchronizes `.venv` with the project dependencies. Commit `uv.lock` to
preserve exact dependency versions.

## Local files

`.venv/`, `config.toml`, and `chroma_db/` are local or generated and ignored by
Git. The application creates `chroma_db/` when it runs. `config.toml` contains
personal scan paths, so never commit it; commit `config.example.toml` instead.

## Status and design

This repository is the experimental successor to
[Simple-RAG](https://github.com/Jedimig08/Simple-RAG), the simpler stable tool.
Shared fixes are carried across deliberately; new layers are developed here.
The code above is layer 1 (plain vector RAG for specific questions). The plan
in [PLAN.md](PLAN.md) adds global-question support on top of it, designed for
an 8 GB, CPU-only laptop: corpus
statistics/metadata for exact inventory answers, extractive cluster cards
reusing existing embeddings (no LLM at index time) for global themes, an
optional spaCy entity layer for relationship tracing, limited LLM cluster
summaries only if a measured benchmark fits the indexing budget, and a
rule-based router answering with one capped-context LLM call. Both indexing
cost and query cost matter.

This repository is public and the project runs on personal data: never commit
the corpus or derived files containing personal text (the Chroma index,
cluster cards, summaries, entity databases, exports, or the real
`config.toml`). The protective `.gitignore` blocks those paths by default.

## Licence

MIT. See [LICENSE](LICENSE).

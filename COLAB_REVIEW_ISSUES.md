# Colab indexing review issues

> Status update (2026-12-26): most issues below were addressed in commit
> `3836e3f` and a real Colab smoke test completed. They are kept as a record
> of the review and the safety checks that motivated the hardening.

Review of commit `d6f1343` ("Implement Colab indexing workflow"),
2026-12-26. These are open risks to check/fix, worst first. The workflow
itself (small notebook, `colab_index.py`, named scan roots, logical paths,
zip validation) is the right structure; the issues below are about failure
modes and safety limits.

## 1. `--prune-missing` can delete too much

If the Drive dataset folder is incomplete, copied badly, or a scan root is
wrong, but some files are still found, pruning deletes chunks for every
"missing" file under that root. There is no safety check such as "this
would delete most of the index, stop", and with `--yes` nobody is asked.

Fix idea: refuse to prune more than a configurable fraction of existing
chunks (or any chunks when a configured root contributed zero files),
unless explicitly overridden.

## 2. Empty dataset can look like success

If `dataset/` exists in Drive but is empty, the notebook restores the old
index, finds no readable files, then saves/downloads the old database
again as if indexing succeeded.

Fix idea: fail loudly when the dataset folder contains no files, and when
the indexer finds no readable files.

## 3. Saving results to Drive is not atomic

`save_results()` copies directly over `local-rag-results.zip` in Drive. If
the copy is interrupted, the previous good index zip can be corrupted.

Fix idea: copy to a temporary name in the same folder, then replace.

## 4. Notebook assumes `uv` exists in Colab

Nothing installs `uv`; `install_dependencies()` just runs
`uv sync --python 3.11`. If the Colab runtime does not provide `uv`, Run
all fails there. The first real Colab smoke test must prove this, along
with Ollama starting cleanly and a second run skipping unchanged files.

## 5. Scan-root names are not validated

Two roots both named `dataset`, or a name containing `/` or `..`, can
collide in logical paths and confuse indexing/pruning.

Fix idea: reject duplicate root names and names with path separators in
`parse_scan_roots()`.

## 6. Older indexing edge cases remain

- A file that becomes empty keeps its old chunks, because the file still
  exists and pruning only removes missing files.
- A failure halfway through re-indexing one file can leave mixed old/new
  chunks until the next successful run.

## 7. Hardcoded Colab config will drift

`render_config()` duplicates models, chunking, and extraction settings
instead of deriving them from `config.example.toml`. Changing the example
later leaves Colab silently using old values.

## Bigger product gap

Colab makes indexing faster, but global questions still do not work:
corpus statistics, cluster cards, and routing are not built yet. That was
the original local-rag goal in `PLAN.md`.

## Suggested fix order

1. Prune safety limit.
2. Empty-dataset failure.
3. Atomic results save.
4. Root-name validation.
5. Colab smoke test (uv, Ollama, incremental second run).

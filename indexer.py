from tqdm import tqdm
from dataset import load_file, format_size, logical_path
import hashlib
import os
import time
from pathlib import Path
import ollama   
from database import collection
from config import (
    BATCH_SIZE,
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    EMBEDDING_MODEL,
    SCAN_ROOTS,
)


def format_rate(byte_count, elapsed_seconds):

    if elapsed_seconds <= 0:
        return "0 B/s"

    return f"{format_size(byte_count / elapsed_seconds)}/s"


# ==========================================
# TEXT CHUNKING
# ==========================================

def split_into_chunks(text):

    chunks = []

    step = CHUNK_SIZE - CHUNK_OVERLAP

    for start in range(0, len(text), step):

        chunk = text[start:start + CHUNK_SIZE].strip()

        if chunk:
            chunks.append(chunk)

    return chunks


# ==========================================
# GENERATE CHUNK IDs
# ==========================================

def make_chunk_id(
    filepath,
    file_hash,
    chunk_index,
    extractor="text",
    extractor_version="1",
):

    identifier = (
        f"{filepath}:"
        f"{file_hash}:"
        f"{EMBEDDING_MODEL}:"
        f"{CHUNK_SIZE}:"
        f"{CHUNK_OVERLAP}:"
        f"{extractor}:"
        f"{extractor_version}:"
        f"{chunk_index}"
    )

    return hashlib.sha256(
        identifier.encode("utf-8")
    ).hexdigest()


# ==========================================
# INDEX A FILE
# ==========================================

def index_file(file_data, progress=None):

    filename = file_data["filename"]
    filepath = file_data["path"]
    content = file_data["content"]
    file_hash = file_data["file_hash"]

    # Split the file
    chunks = split_into_chunks(content)

    # Retrieve previously indexed chunks for this file
    existing = collection.get(
        where={"path": filepath},
        include=["metadatas"]
    )

    old_ids = existing["ids"]

    legacy_ids = []
    physical_path = file_data.get("physical_path")

    if physical_path and physical_path != filepath:
        legacy = collection.get(
            where={"path": physical_path},
            include=["metadatas"]
        )
        legacy_ids = legacy["ids"]

    if not chunks:
        if old_ids:
            collection.delete(ids=old_ids)
        if legacy_ids:
            collection.delete(ids=legacy_ids)

        return "empty", 0

    # Generate IDs for the new chunks
    expected_ids = [
        make_chunk_id(
            filepath,
            file_hash,
            i,
            file_data.get("extractor", "text"),
            file_data.get("extractor_version", "1"),
        )
        for i in range(len(chunks))
    ]

    # Check whether the file is already indexed
    if set(expected_ids).issubset(set(old_ids)):

        obsolete_ids = [
            item_id for item_id in old_ids
            if item_id not in expected_ids
        ]

        if obsolete_ids:
            collection.delete(ids=obsolete_ids)

        if legacy_ids:
            collection.delete(ids=legacy_ids)

        if progress is not None:
            progress.update(len(chunks))

        return "unchanged", len(chunks)

    # ======================================
    # VECTORIZE AND STORE IN BATCHES
    # ======================================

    for start in range(0, len(chunks), BATCH_SIZE):

        batch = chunks[start:start + BATCH_SIZE]

        # Generate embeddings using Ollama
        response = ollama.embed(
            model=EMBEDDING_MODEL,
            input=batch
        )

        embeddings = response["embeddings"]

        if len(embeddings) != len(batch):
            raise RuntimeError(
                "Embedding count does not match chunk count"
            )

        # Create chunk IDs
        ids = [
            make_chunk_id(
                filepath,
                file_hash,
                start + i,
                file_data.get("extractor", "text"),
                file_data.get("extractor_version", "1"),
            )
            for i in range(len(batch))
        ]

        # Store source information
        metadatas = [
            {
                "filename": filename,
                "path": filepath,
                "file_hash": file_hash,
                "chunk_index": start + i
            }
            for i in range(len(batch))
        ]

        # Send vectors and text to ChromaDB
        collection.upsert(
            ids=ids,
            documents=batch,
            embeddings=embeddings,
            metadatas=metadatas
        )

        if progress is not None:
            progress.update(len(batch))

    # ======================================
    # REMOVE OUTDATED CHUNKS
    # ======================================

    obsolete_ids = [
        item_id for item_id in old_ids
        if item_id not in expected_ids
    ]

    if obsolete_ids:
        collection.delete(ids=obsolete_ids)

    if legacy_ids:
        collection.delete(ids=legacy_ids)

    return "indexed", len(chunks)


def index_files(files):

    print("\nStarting indexing...\n")

    indexed = 0
    unchanged = 0
    skipped = 0
    failed = 0
    total_chunks = 0

    file_entries = []
    estimated_total_chunks = 0
    chunk_step = CHUNK_SIZE - CHUNK_OVERLAP

    for filepath in files:

        try:
            file_size = os.path.getsize(filepath)
        except OSError:
            file_size = 0

        file_entries.append((filepath, file_size))
        estimated_total_chunks += (
            file_size + chunk_step - 1
        ) // chunk_step

    processed_bytes = 0
    started_at = time.monotonic()

    def update_rate():
        progress.set_postfix(
            indexed=indexed,
            unchanged=unchanged,
            failed=failed,
            rate=format_rate(
                processed_bytes,
                time.monotonic() - started_at
            )
        )

    # Process all discovered files
    with tqdm(
        total=estimated_total_chunks,
        desc="Indexing (estimated)",
        unit="chunk"
    ) as progress:

        for filepath, file_size in file_entries:

            # Read one file
            file_data = load_file(filepath)

            if file_data is None:
                skipped += 1
                update_rate()
                continue

            processed_bytes += file_size

            try:

                # Send file to the individual indexer
                status, chunk_count = index_file(file_data, progress)

                if status == "indexed":
                    indexed += 1
                    total_chunks += chunk_count

                elif status == "unchanged":
                    unchanged += 1

                else:
                    skipped += 1

            except Exception as error:

                failed += 1

                tqdm.write(
                    f"Failed: {filepath} - {error}"
                )

            update_rate()

    # Final report
    print("\n========== INDEXING COMPLETE ==========")

    print(f"New/updated files: {indexed}")
    print(f"Unchanged files:   {unchanged}")
    print(f"Skipped files:     {skipped}")
    print(f"Failed files:      {failed}")

    print("---------------------------------------")

    print(f"New chunks:        {total_chunks}")
    print(f"Total DB chunks:   {collection.count()}")
    print(
        f"Average rate:      "
        f"{format_rate(processed_bytes, time.monotonic() - started_at)}"
    )

    print("=======================================\n")

    return failed


def _belongs_to_root(path, root):
    if not path:
        return False

    if path == root.name or path.startswith(root.name + "/"):
        return True

    if os.path.isabs(path):
        candidate = Path(path).resolve()
        root_path = root.path.resolve()
        return candidate == root_path or root_path in candidate.parents

    return False


def prune_missing(files, max_prune_fraction=0.5, force=False):
    active_paths = {
        logical_path(filepath)
        for filepath in files
    }
    existing = collection.get(include=["metadatas"])
    existing_ids = existing["ids"]
    existing_metadatas = existing["metadatas"]

    if not existing_ids:
        print("Pruned missing chunks: 0")
        return 0

    obsolete_ids = []
    roots_with_existing_chunks = set()

    for item_id, metadata in zip(existing_ids, existing_metadatas):
        path = metadata.get("path")

        for root in SCAN_ROOTS:
            if _belongs_to_root(path, root):
                roots_with_existing_chunks.add(root.name)
                break

        if path in active_paths:
            continue

        if any(_belongs_to_root(path, root) for root in SCAN_ROOTS):
            obsolete_ids.append(item_id)

    if not force:
        roots_with_active_files = {
            root.name
            for root in SCAN_ROOTS
            if any(
                active == root.name or active.startswith(root.name + "/")
                for active in active_paths
            )
        }
        empty_roots = sorted(roots_with_existing_chunks - roots_with_active_files)
        if empty_roots:
            raise RuntimeError(
                "Refusing to prune because configured scan root(s) with "
                f"existing chunks contributed zero active files: {empty_roots}. "
                "Re-run with --force-prune if this deletion is intentional."
            )

        if obsolete_ids and (len(obsolete_ids) / len(existing_ids)) > max_prune_fraction:
            raise RuntimeError(
                f"Refusing to prune {len(obsolete_ids)} of {len(existing_ids)} "
                f"chunks (exceeds {max_prune_fraction:.0%} safety limit). "
                "Re-run with --force-prune if this deletion is intentional."
            )

    if obsolete_ids:
        collection.delete(ids=obsolete_ids)

    print(f"Pruned missing chunks: {len(obsolete_ids)}")
    return len(obsolete_ids)


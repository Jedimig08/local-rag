import io
import unittest
from pathlib import Path
from contextlib import redirect_stdout
from unittest import mock

import indexer
from config import ScanRoot


class FakeProgress:

    def __init__(self, **kwargs):
        self.postfixes = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def set_postfix(self, **kwargs):
        self.postfixes.append(kwargs)

    def update(self, count):
        pass


class RateTests(unittest.TestCase):

    def test_index_file_deletes_legacy_absolute_chunks(self):
        file_data = {
            "filename": "notes.md",
            "path": "dataset/notes.md",
            "physical_path": "/tmp/dataset/notes.md",
            "content": "x",
            "file_hash": "hash",
        }

        with mock.patch.object(
            indexer, "split_into_chunks", return_value=["chunk"]
        ), mock.patch.object(
            indexer.collection,
            "get",
            side_effect=[
                {"ids": []},
                {"ids": ["legacy-id"]},
            ],
        ), mock.patch.object(
            indexer.ollama,
            "embed",
            return_value={"embeddings": [[0.1]]},
        ), mock.patch.object(
            indexer.collection, "upsert"
        ), mock.patch.object(
            indexer.collection, "delete"
        ) as delete:
            indexer.index_file(file_data)

        delete.assert_called_once_with(ids=["legacy-id"])

    def test_prune_missing_only_deletes_configured_roots(self):
        root = Path("/tmp/dataset")
        roots = [ScanRoot(name="dataset", path=root)]
        existing = {
            "ids": ["active", "deleted", "unrelated"],
            "metadatas": [
                {"path": "dataset/notes/a.md"},
                {"path": "dataset/notes/b.md"},
                {"path": "other/notes/c.md"},
            ],
        }

        with mock.patch.object(indexer, "SCAN_ROOTS", roots), \
                mock.patch("dataset.SCAN_ROOTS", roots), \
                mock.patch.object(
                    indexer.collection, "get", return_value=existing
                ), mock.patch.object(
                    indexer.collection, "delete"
                ) as delete, redirect_stdout(io.StringIO()):
            indexer.prune_missing([root / "notes" / "a.md"])

        delete.assert_called_once_with(ids=["deleted"])

    def test_index_file_deletes_old_chunks_when_file_becomes_empty(self):
        file_data = {
            "filename": "notes.md",
            "path": "dataset/notes.md",
            "physical_path": "/tmp/dataset/notes.md",
            "content": "   ",
            "file_hash": "hash",
        }

        with mock.patch.object(
            indexer, "split_into_chunks", return_value=[]
        ), mock.patch.object(
            indexer.collection,
            "get",
            side_effect=[
                {"ids": ["old-id"]},
                {"ids": ["legacy-id"]},
            ],
        ), mock.patch.object(
            indexer.collection, "delete"
        ) as delete:
            status, count = indexer.index_file(file_data)

        self.assertEqual((status, count), ("empty", 0))
        self.assertEqual(
            delete.call_args_list,
            [
                mock.call(ids=["old-id"]),
                mock.call(ids=["legacy-id"]),
            ],
        )

    def test_prune_missing_refuses_to_exceed_safety_limit(self):
        root = Path("/tmp/dataset")
        roots = [ScanRoot(name="dataset", path=root)]
        existing = {
            "ids": ["keep", "del-1", "del-2", "del-3"],
            "metadatas": [
                {"path": "dataset/a.md"},
                {"path": "dataset/b.md"},
                {"path": "dataset/c.md"},
                {"path": "dataset/d.md"},
            ],
        }

        with mock.patch.object(indexer, "SCAN_ROOTS", roots), \
                mock.patch("dataset.SCAN_ROOTS", roots), \
                mock.patch.object(
                    indexer.collection, "get", return_value=existing
                ), mock.patch.object(
                    indexer.collection, "delete"
                ) as delete:
            with self.assertRaisesRegex(RuntimeError, "safety limit"):
                indexer.prune_missing([root / "a.md"])

            delete.assert_not_called()

            pruned = indexer.prune_missing([root / "a.md"], force=True)

        self.assertEqual(pruned, 3)
        delete.assert_called_once_with(ids=["del-1", "del-2", "del-3"])

    def test_prune_missing_refuses_when_root_with_chunks_has_zero_files(self):
        root_a = Path("/tmp/a")
        root_b = Path("/tmp/b")
        roots = [
            ScanRoot(name="a", path=root_a),
            ScanRoot(name="b", path=root_b),
        ]
        existing = {
            "ids": ["a1", "a2", "a3", "b1"],
            "metadatas": [
                {"path": "a/1.md"},
                {"path": "a/2.md"},
                {"path": "a/3.md"},
                {"path": "b/1.md"},
            ],
        }

        with mock.patch.object(indexer, "SCAN_ROOTS", roots), \
                mock.patch("dataset.SCAN_ROOTS", roots), \
                mock.patch.object(
                    indexer.collection, "get", return_value=existing
                ), mock.patch.object(
                    indexer.collection, "delete"
                ) as delete:
            with self.assertRaisesRegex(RuntimeError, "zero active files"):
                indexer.prune_missing([
                    root_a / "1.md",
                    root_a / "2.md",
                    root_a / "3.md",
                ])

        delete.assert_not_called()

    def test_format_rate_uses_best_fit_unit(self):
        self.assertEqual(indexer.format_rate(512, 1), "512.00 B/s")
        self.assertEqual(indexer.format_rate(2 * 1024, 1), "2.00 KB/s")
        self.assertEqual(indexer.format_rate(3 * 1024 ** 2, 1), "3.00 MB/s")
        self.assertEqual(indexer.format_rate(4 * 1024 ** 3, 1), "4.00 GB/s")

    def test_format_rate_without_elapsed_time(self):
        self.assertEqual(indexer.format_rate(0, 0), "0 B/s")

    def test_index_files_reports_rate(self):
        progress = FakeProgress()
        file_data = {
            "filename": "notes.md",
            "path": "/tmp/notes.md",
            "content": "x" * 3000,
            "file_hash": "hash",
        }

        with mock.patch.object(
            indexer, "load_file", return_value=file_data
        ), mock.patch.object(
            indexer, "index_file", return_value=("indexed", 3)
        ), mock.patch.object(
            indexer.os.path, "getsize", return_value=3000
        ), mock.patch.object(
            indexer, "collection"
        ), mock.patch.object(
            indexer, "tqdm", return_value=progress
        ), redirect_stdout(io.StringIO()):
            indexer.index_files(["/tmp/notes.md"])

        self.assertTrue(progress.postfixes)
        self.assertIn("rate", progress.postfixes[-1])
        self.assertTrue(progress.postfixes[-1]["rate"].endswith("/s"))

    def test_chunk_ids_include_extractor_version(self):
        base = indexer.make_chunk_id(
            "/tmp/notes.md",
            "hash",
            0,
            extractor="text",
            extractor_version="1",
        )
        changed = indexer.make_chunk_id(
            "/tmp/notes.md",
            "hash",
            0,
            extractor="text",
            extractor_version="2",
        )

        self.assertNotEqual(base, changed)


if __name__ == "__main__":
    unittest.main()

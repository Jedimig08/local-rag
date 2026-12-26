import sys
import tempfile
import tomllib
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import colab_index


class DatasetCopyTests(unittest.TestCase):

    def test_copy_dataset_copies_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source"
            source.mkdir()
            (source / "notes.md").write_text("notes", encoding="utf-8")
            destination = root / "destination"

            colab_index.copy_dataset(source, destination)

            self.assertEqual(
                (destination / "notes.md").read_text(encoding="utf-8"),
                "notes",
            )

    def test_copy_dataset_rejects_destination_inside_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source"
            source.mkdir()

            with self.assertRaisesRegex(RuntimeError, "inside"):
                colab_index.copy_dataset(source, source / "copy")

    def test_copy_dataset_rejects_destination_parent_of_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source"
            source.mkdir()

            with self.assertRaisesRegex(RuntimeError, "inside"):
                colab_index.copy_dataset(source, root)


class ResultsZipTests(unittest.TestCase):

    def test_restore_previous_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            zip_path = root / "results.zip"

            with zipfile.ZipFile(zip_path, "w") as archive:
                archive.writestr("chroma_db/", "")
                archive.writestr("chroma_db/header.bin", "header")
                archive.writestr("config.toml", "config")

            database = root / "chroma_db"
            self.assertTrue(
                colab_index.restore_previous_index(zip_path, database)
            )
            self.assertEqual(
                (database / "header.bin").read_text(encoding="utf-8"),
                "header",
            )

    def test_restore_rejects_zip_slip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            zip_path = root / "results.zip"

            with zipfile.ZipFile(zip_path, "w") as archive:
                archive.writestr("../escape.txt", "escape")

            with self.assertRaisesRegex(RuntimeError, "Unsafe"):
                colab_index.restore_previous_index(
                    zip_path,
                    root / "chroma_db",
                )


class ConfigTests(unittest.TestCase):

    def test_config_uses_named_dataset_root_and_batch_128(self):
        config = colab_index.render_config()
        parsed = tomllib.loads(config)

        self.assertEqual(
            parsed["scan_dirs"],
            [{"name": "dataset", "path": "/content/dataset"}],
        )
        self.assertEqual(parsed["exclude_patterns"], [])
        self.assertEqual(parsed["indexing"]["batch_size"], 128)
        self.assertEqual(
            parsed["models"]["chat"],
            colab_index.get_chat_model(),
        )

    def test_create_results_zip_supports_external_database_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_dir = root / "chroma_db"
            db_dir.mkdir()
            (db_dir / "header.bin").write_text("header", encoding="utf-8")
            config_file = root / "config.toml"
            config_file.write_text("config", encoding="utf-8")
            zip_path = root / "out.zip"

            colab_index.create_results_zip(
                zip_path,
                database_path=db_dir,
                config_path=config_file,
            )

            with zipfile.ZipFile(zip_path) as archive:
                self.assertEqual(
                    sorted(archive.namelist()),
                    ["chroma_db/header.bin", "config.toml"],
                )

    def test_save_results_replaces_target_atomically(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "local-rag-results.zip"
            src.write_bytes(b"new-zip-bytes")
            drive = root / "drive"
            drive.mkdir()
            old_target = drive / "local-rag-results.zip"
            old_target.write_bytes(b"old-zip-bytes")

            saved = colab_index.save_results(src, drive)

            self.assertEqual(saved, old_target)
            self.assertEqual(saved.read_bytes(), b"new-zip-bytes")
            leftovers = [p for p in drive.iterdir() if p.name.startswith(".")]
            self.assertEqual(leftovers, [])


class AutomationTests(unittest.TestCase):

    def test_install_dependencies_installs_uv_when_missing(self):
        with mock.patch.object(
            colab_index.shutil, "which", return_value=None
        ), mock.patch.object(
            colab_index.subprocess, "run"
        ) as run:
            colab_index.install_dependencies()

        self.assertEqual(
            run.call_args_list,
            [
                mock.call(
                    [sys.executable, "-m", "pip", "install", "--quiet", "uv"],
                    check=True,
                ),
                mock.call(
                    ["uv", "sync", "--python", "3.11"],
                    cwd=colab_index.PROJECT_DIR,
                    check=True,
                ),
            ],
        )

    def test_install_ollama_uses_direct_binary(self):
        with mock.patch.object(
            colab_index.shutil, "which", return_value="/usr/bin/zstd"
        ), mock.patch.object(
            colab_index.subprocess, "run"
        ) as run:
            colab_index.install_ollama()

        self.assertEqual(
            run.call_args_list,
            [
                mock.call(
                    [
                        "curl",
                        "-fsSL",
                        "https://ollama.com/download/ollama-linux-amd64.tar.zst",
                        "-o",
                        "/tmp/ollama.tar.zst",
                    ],
                    check=True,
                ),
                mock.call(
                    [
                        "zstd",
                        "-d",
                        "-f",
                        "/tmp/ollama.tar.zst",
                        "-o",
                        "/tmp/ollama.tar",
                    ],
                    check=True,
                ),
                mock.call(
                    [
                        "tar",
                        "-C",
                        "/usr/local",
                        "-xf",
                        "/tmp/ollama.tar",
                    ],
                    check=True,
                ),
            ],
        )

    def test_install_ollama_installs_zstd_when_missing(self):
        with mock.patch.object(
            colab_index.shutil, "which", return_value=None
        ), mock.patch.object(
            colab_index.subprocess, "run"
        ) as run:
            colab_index.install_ollama()

        self.assertEqual(
            run.call_args_list[:2],
            [
                mock.call(["apt-get", "update", "-qq"], check=True),
                mock.call(["apt-get", "install", "-y", "-qq", "zstd"], check=True),
            ],
        )

    def test_run_colab_fails_loudly_on_empty_dataset(self):
        with mock.patch.object(
            colab_index, "describe_dataset", return_value=(0, 0)
        ), mock.patch.object(
            colab_index, "copy_dataset"
        ) as copy_dataset:
            with self.assertRaisesRegex(RuntimeError, "no files"):
                colab_index.run_colab(Path("/tmp/local-rag-colab"))

        copy_dataset.assert_not_called()

    def test_fresh_index_and_chat_model_flags(self):
        process = mock.Mock()
        drive_dir = Path("/tmp/local-rag-colab")

        with mock.patch.object(
            colab_index, "describe_dataset", return_value=(2, 100)
        ), mock.patch.object(
            colab_index, "copy_dataset"
        ), mock.patch.object(
            colab_index, "restore_previous_index"
        ) as restore, mock.patch.object(
            colab_index, "remove_database"
        ) as remove, mock.patch.object(
            colab_index, "write_config"
        ), mock.patch.object(
            colab_index, "install_dependencies"
        ), mock.patch.object(
            colab_index, "install_ollama"
        ), mock.patch.object(
            colab_index, "start_ollama", return_value=process
        ), mock.patch.object(
            colab_index, "pull_model"
        ) as pull, mock.patch.object(
            colab_index, "run_indexer"
        ), mock.patch.object(
            colab_index, "create_results_zip"
        ), mock.patch.object(
            colab_index, "save_results",
            return_value=drive_dir / "local-rag-results.zip",
        ), mock.patch.object(
            colab_index, "download_results"
        ) as download:
            colab_index.run_colab(
                drive_dir,
                fresh_index=True,
                with_chat_model=True,
                download_results_enabled=False,
            )

        restore.assert_not_called()
        remove.assert_called_once_with()
        self.assertEqual(
            pull.call_args_list,
            [
                mock.call("all-minilm"),
                mock.call(colab_index.CHAT_MODEL),
            ],
        )
        download.assert_not_called()
        process.terminate.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()

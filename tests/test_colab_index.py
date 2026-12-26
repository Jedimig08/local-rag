import tempfile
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

        self.assertIn(
            '{ name = "dataset", path = "/content/dataset" }',
            config,
        )
        self.assertIn("batch_size = 128", config)


class AutomationTests(unittest.TestCase):

    def test_install_ollama_uses_direct_binary(self):
        with mock.patch.object(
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

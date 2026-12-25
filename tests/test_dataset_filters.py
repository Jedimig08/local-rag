import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import dataset
from config import ScanRoot


class DirectoryFilterTests(unittest.TestCase):

    def test_hidden_directories_are_skipped(self):
        self.assertTrue(dataset.is_hidden_directory(".config"))
        self.assertTrue(dataset.is_hidden_directory(".arduino15"))
        self.assertFalse(dataset.is_hidden_directory("Documents"))
        self.assertFalse(dataset.is_hidden_directory("Work"))

    def test_allowed_hidden_directories_are_kept(self):
        with mock.patch.object(dataset, "ALLOWED_HIDDEN_DIRS", {".notes"}):
            self.assertFalse(dataset.is_hidden_directory(".notes"))
            self.assertTrue(dataset.is_hidden_directory(".config"))

    def test_toolchain_directories_are_skipped(self):
        skipped = (
            "Android",
            "Sdk",
            "build-tools",
            "docs",
            "examples",
            "node_modules",
            "esp-idf-v5.5.1",
        )
        kept = ("Documents", "Downloads", "Work", "Projects")

        for name in skipped:
            with self.subTest(skipped=name):
                self.assertTrue(dataset.is_cache_toolchain_directory(name))

        for name in kept:
            with self.subTest(kept=name):
                self.assertFalse(dataset.is_cache_toolchain_directory(name))

    def test_project_directory_is_skipped(self):
        self.assertTrue(dataset.is_project_directory(dataset.PROJECT_DIR))
        self.assertFalse(
            dataset.is_project_directory(dataset.PROJECT_DIR.parent)
        )

    def test_configured_path_patterns_are_skipped(self):
        patterns = (
            "**/app/src/main/assets/**",
            "**/gradle/**",
        )

        with mock.patch.object(dataset, "EXCLUDE_PATTERNS", patterns):
            self.assertTrue(dataset.is_excluded_path(
                "/home/user/Work/CommandHub/"
                "app/src/main/assets/web/camera_hub.html"
            ))
            self.assertTrue(dataset.is_excluded_path(
                "/home/user/Work/CommandHub/gradle/libs.versions.toml"
            ))
            self.assertFalse(dataset.is_excluded_path(
                "/home/user/Work/CommandHub/app/src/main/java/Main.kt"
            ))


class FilenameFilterTests(unittest.TestCase):

    def test_junk_filenames_are_skipped(self):
        names = (
            "LICENSE.txt",
            "NOTICE.csv",
            "keywords.txt",
            "CMakeLists.txt",
            "strings.xml",
            "donottranslate-cldr.xml",
            "partitions.csv",
            "ci.yml",
            "libstdc++.a-gdb.py",
            "jquery.js",
            "search.js",
            "annotated.html",
            "_firmata_8h_source.html",
            "classfirmata-members.html",
        )

        for name in names:
            with self.subTest(name=name):
                self.assertTrue(dataset.is_junk_filename(name))

    def test_personal_filenames_are_kept(self):
        names = (
            "notes.md",
            "thesis.pdf",
            "resume.docx",
            "journal.txt",
            "ideas.py",
            "README.md",
            "budget.csv",
            "todo.yaml",
        )

        for name in names:
            with self.subTest(name=name):
                self.assertFalse(dataset.is_junk_filename(name))

    def test_personal_extensions_are_kept(self):
        self.assertTrue(dataset.has_personal_extension("notes.md"))
        self.assertTrue(dataset.has_personal_extension("scan.PDF"))
        self.assertFalse(dataset.has_personal_extension("image.png"))

    def test_log_detection_still_works(self):
        self.assertTrue(dataset.has_log_filename("server.log"))
        self.assertTrue(dataset.has_log_filename("app_info.log"))
        self.assertFalse(dataset.has_log_filename("notes.md"))

        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "output.txt"
            log.write_text(
                "2026-12-21 10:00:00 INFO started\n"
                "2026-12-21 10:00:01 DEBUG step\n"
                "2026-12-21 10:00:02 ERROR failed\n",
                encoding="utf-8",
            )
            notes = Path(tmp) / "notes.md"
            notes.write_text(
                "# Notes\n\nA short personal note.\n",
                encoding="utf-8",
            )

            formatted = Path(tmp) / "service.txt"
            formatted.write_text(
                "[INFO] starting\n"
                "[DEBUG] loading config\n"
                "[ERROR] failed to connect\n"
                "[INFO] retrying\n",
                encoding="utf-8",
            )
            trace_only = Path(tmp) / "script.txt"
            trace_only.write_text(
                "except Exception as error:\n"
                "    raise RuntimeError from error\n"
                "except ValueError as error:\n"
                "    print(error)\n"
                "except TypeError as error:\n"
                "    print(error)\n",
                encoding="utf-8",
            )

            self.assertTrue(dataset.has_log_content(log))
            self.assertTrue(dataset.has_log_content(formatted))
            self.assertFalse(dataset.has_log_content(notes))
            self.assertFalse(dataset.has_log_content(trace_only))


class DiscoveryTests(unittest.TestCase):

    def test_logical_path_uses_named_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "dataset"
            file_path = root / "notes" / "a.md"

            with mock.patch.object(
                dataset,
                "SCAN_ROOTS",
                [ScanRoot(name="dataset", path=root)],
            ):
                logical = dataset.logical_path(file_path)

            self.assertEqual(logical, "dataset/notes/a.md")

    def test_discovery_keeps_only_personal_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            personal = root / "personal"
            personal.mkdir()

            note = personal / "notes.md"
            note.write_text(
                "# Notes\n\n" + ("A personal thought. " * 30) + "\n",
                encoding="utf-8",
            )
            (personal / "LICENSE.txt").write_text(
                "License text that should be skipped.\n",
                encoding="utf-8",
            )
            (personal / "tiny.md").write_text("hi\n", encoding="utf-8")

            hidden = root / ".config"
            hidden.mkdir()
            (hidden / "settings.json").write_text(
                '{"key": "value"}\n',
                encoding="utf-8",
            )

            toolchain = root / "Android"
            toolchain.mkdir()
            (toolchain / "strings.xml").write_text(
                "<resources><string>hello</string></resources>\n",
                encoding="utf-8",
            )

            assets = root / "project" / "app" / "src" / "main" / "assets"
            assets.mkdir(parents=True)
            (assets / "camera_hub.html").write_text(
                "<html>asset</html>\n",
                encoding="utf-8",
            )
            gradle = root / "project" / "gradle"
            gradle.mkdir()
            (gradle / "libs.versions.toml").write_text(
                "[versions]\n",
                encoding="utf-8",
            )

            with mock.patch.object(dataset, "SCAN_DIRS", [root]), \
                    mock.patch.object(
                        dataset,
                        "EXCLUDE_PATTERNS",
                        (
                            "**/app/src/main/assets/**",
                            "**/gradle/**",
                        ),
                    ), \
                    redirect_stdout(io.StringIO()):
                files = dataset.discover_files()

            self.assertEqual(files, [str(note), str(personal / "tiny.md")])


if __name__ == "__main__":
    unittest.main()

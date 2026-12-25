import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import export


class MountDetectionTests(unittest.TestCase):

    def test_collects_mount_on_usb_child_partition(self):
        devices = [{
            "name": "sdb",
            "tran": "usb",
            "children": [
                {"name": "sdb1", "mountpoint": "/run/media/mnadais/USB"}
            ],
        }]

        self.assertEqual(
            export.collect_usb_mounts(devices),
            [Path("/run/media/mnadais/USB")],
        )

    def test_falls_back_to_removable_media_roots(self):
        with mock.patch.object(
            export.subprocess, "run", side_effect=OSError
        ), mock.patch.object(
            export,
            "REMOVABLE_ROOTS",
            (Path("/media/mnadais"),)
        ), mock.patch.object(
            Path, "is_dir", return_value=True
        ), mock.patch.object(
            Path, "iterdir", return_value=[Path("/media/mnadais/STICK")]
        ), mock.patch.object(
            Path, "is_mount", return_value=True
        ):
            mounts = export.find_usb_mountpoints()

        self.assertEqual(mounts, [Path("/media/mnadais/STICK")])

    def test_single_detected_drive_is_selected(self):
        with mock.patch.object(
            export,
            "find_usb_mountpoints",
            return_value=[Path("/tmp/usb")]
        ), mock.patch.object(
            Path, "is_dir", return_value=True
        ), mock.patch.object(
            export.os, "access", return_value=True
        ):
            mount = export.select_usb_mount()

        self.assertEqual(mount, Path("/tmp/usb"))

    def test_multiple_drives_require_explicit_choice(self):
        with mock.patch.object(
            export,
            "find_usb_mountpoints",
            return_value=[Path("/tmp/a"), Path("/tmp/b")]
        ), mock.patch.object(
            Path, "is_dir", return_value=True
        ), mock.patch.object(
            export.os, "access", return_value=True
        ), self.assertRaises(RuntimeError):
            export.select_usb_mount()

    def test_explicit_usb_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(
                export.select_usb_mount(tmp),
                Path(tmp).resolve(),
            )

    def test_destination_inside_scan_dir_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = io.StringIO()

            with redirect_stdout(output), mock.patch.object(
                export, "SCAN_DIRS", [Path(tmp)]
            ):
                destination = export.select_destination(
                    local_dir=str(Path(tmp) / "export")
                )

            self.assertEqual(destination, Path(tmp) / "export")
            self.assertIn("Warning", output.getvalue())


class DestinationTests(unittest.TestCase):

    def test_local_directory_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "out"

            with redirect_stdout(io.StringIO()), mock.patch.object(
                export, "SCAN_DIRS", []
            ):
                destination = export.select_destination(
                    local_dir=str(target)
                )

            self.assertEqual(destination, target.resolve())
            self.assertTrue(destination.is_dir())

    def test_usb_destination_uses_subfolder(self):
        with mock.patch.object(
            export, "select_usb_mount", return_value=Path("/tmp/usb")
        ), mock.patch.object(
            export, "SCAN_DIRS", []
        ), redirect_stdout(io.StringIO()):
            destination = export.select_destination(usb="auto")

        self.assertEqual(
            destination,
            Path("/tmp/usb") / export.USB_FOLDER_NAME,
        )

    def test_explicit_usb_path_is_used(self):
        with mock.patch.object(
            export, "select_usb_mount", return_value=Path("/tmp/stick")
        ) as select, mock.patch.object(
            export, "SCAN_DIRS", []
        ), redirect_stdout(io.StringIO()):
            destination = export.select_destination(usb="/tmp/stick")

        select.assert_called_once_with("/tmp/stick")
        self.assertEqual(
            destination,
            Path("/tmp/stick") / export.USB_FOLDER_NAME,
        )


class CopyTests(unittest.TestCase):

    def test_relative_destination_keeps_home_structure(self):
        result = export.relative_destination(
            Path.home() / "Documents" / "notes.md"
        )

        self.assertEqual(result, Path("Documents/notes.md"))

    def test_copy_and_skip_identical_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source" / "Documents" / "notes.md"
            source.parent.mkdir(parents=True)
            source.write_text("hello\n" * 100, encoding="utf-8")
            destination = root / "usb" / export.USB_FOLDER_NAME

            with mock.patch.object(
                Path, "home", return_value=root / "source"
            ), redirect_stdout(io.StringIO()):
                copied, unchanged, failed, size = (
                    export.copy_files([str(source)], destination)
                )
                copied_again, unchanged_again, failed_again, _ = (
                    export.copy_files([str(source)], destination)
                )

            self.assertEqual((copied, unchanged, failed), (1, 0, 0))
            self.assertEqual(
                (copied_again, unchanged_again, failed_again),
                (0, 1, 0),
            )
            self.assertEqual(size, source.stat().st_size)
            self.assertEqual(
                (destination / "Documents" / "notes.md").read_text(
                    encoding="utf-8"
                ),
                source.read_text(encoding="utf-8"),
            )

    def test_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "notes.md"
            source.write_text("hello\n" * 100, encoding="utf-8")
            destination = root / "usb" / export.USB_FOLDER_NAME

            with mock.patch.object(
                Path, "home", return_value=root
            ), redirect_stdout(io.StringIO()):
                copied, unchanged, failed, _ = export.copy_files(
                    [str(source)], destination, dry_run=True
                )

            self.assertEqual((copied, unchanged, failed), (1, 0, 0))
            self.assertFalse(destination.exists())


class MainTests(unittest.TestCase):

    def test_no_arguments_prints_help(self):
        output = io.StringIO()

        with mock.patch.object(
            sys, "argv", ["export.py"]
        ), mock.patch.object(
            export, "select_destination"
        ) as select, mock.patch.object(
            export, "discover_files"
        ) as discover, redirect_stdout(output):
            export.main()

        select.assert_not_called()
        discover.assert_not_called()
        self.assertIn("--usb", output.getvalue())
        self.assertIn("--dir", output.getvalue())
        self.assertIn("--dry-run", output.getvalue())

    def test_destination_is_selected_before_discovery(self):
        with mock.patch.object(
            sys, "argv", ["export.py", "--usb"]
        ), mock.patch.object(
            export,
            "select_destination",
            side_effect=RuntimeError("No mounted USB drive found."),
        ), mock.patch.object(
            export, "discover_files"
        ) as discover, redirect_stdout(io.StringIO()):
            export.main()

        discover.assert_not_called()


if __name__ == "__main__":
    unittest.main()

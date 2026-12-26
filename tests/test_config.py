import unittest
from pathlib import Path

from config import ScanRoot, parse_scan_roots


class ScanRootTests(unittest.TestCase):

    def test_named_roots_and_plain_paths(self):
        roots = parse_scan_roots([
            "/tmp/plain",
            {"name": "dataset", "path": "/tmp/data"},
        ])

        self.assertEqual(
            roots,
            [
                ScanRoot(name="plain", path=Path("/tmp/plain")),
                ScanRoot(name="dataset", path=Path("/tmp/data")),
            ],
        )

    def test_rejects_duplicate_root_names(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            parse_scan_roots([
                {"name": "dataset", "path": "/tmp/a"},
                {"name": "dataset", "path": "/tmp/b"},
            ])

    def test_rejects_invalid_root_names(self):
        for bad_name in ("", "   ", "a/b", "a\\b", ".", ".."):
            with self.subTest(name=bad_name):
                with self.assertRaisesRegex(ValueError, "Invalid"):
                    parse_scan_roots([
                        {"name": bad_name, "path": "/tmp/a"},
                    ])


if __name__ == "__main__":
    unittest.main()

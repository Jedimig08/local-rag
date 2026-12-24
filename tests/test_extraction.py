import io
import sqlite3
import tempfile
import unittest
from pathlib import Path

from docx import Document
from odf.opendocument import OpenDocumentText
from odf.text import P
from pypdf import PdfWriter
from pypdf.generic import (
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
)

import dataset
from extraction import ExtractionError, extract_file


def extraction_config(*formats, sqlite_config=None):
    return {
        "enabled_formats": list(formats),
        "sqlite": sqlite_config or {
            "enabled": False,
            "max_rows_per_table": 10000,
            "databases": [],
        },
    }


def create_pdf(path, text="Hello PDF"):
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)

    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    font_ref = writer._add_object(font)
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({
            NameObject("/F1"): font_ref,
        }),
    })

    stream = DecodedStreamObject()
    stream.set_data(
        f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("ascii")
    )
    page[NameObject("/Contents")] = writer._add_object(stream)

    with path.open("wb") as file:
        writer.write(file)


class TextExtractionTests(unittest.TestCase):

    def test_utf8_text_keeps_short_notes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "short.md"
            path.write_text("Hi", encoding="utf-8")

            result = extract_file(
                path,
                extraction_config("text"),
            )

            self.assertEqual(result.text, "Hi")
            self.assertEqual(result.extractor, "text")
            self.assertTrue(dataset.is_readable(path))

            loaded = dataset.load_file(path)
            self.assertEqual(loaded["content"], "Hi")
            self.assertEqual(loaded["extractor"], "text")
            self.assertEqual(loaded["extractor_version"], "1")

    def test_utf8_bom_is_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bom.txt"
            path.write_bytes(b"\xef\xbb\xbfHello")

            result = extract_file(
                path,
                extraction_config("text"),
            )

            self.assertEqual(result.text, "Hello")

    def test_nul_bytes_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "binary.txt"
            path.write_bytes(b"Hello\x00world")

            with self.assertRaises(ExtractionError):
                extract_file(path, extraction_config("text"))

            self.assertFalse(dataset.is_readable(path))

    def test_invalid_utf8_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "invalid.txt"
            path.write_bytes(b"\xff\xfe")

            with self.assertRaises(ExtractionError):
                extract_file(path, extraction_config("text"))

            self.assertIsNone(dataset.load_file(path))

    def test_empty_text_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty.txt"
            path.write_text("", encoding="utf-8")

            with self.assertRaises(ExtractionError):
                extract_file(path, extraction_config("text"))


class MarkupExtractionTests(unittest.TestCase):

    def test_html_extracts_visible_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.html"
            path.write_text(
                "<h1>Heading</h1>"
                "<p>Useful <b>text</b>.</p>"
                "<script>hidden()</script>"
                "<style>.hidden { display: none; }</style>",
                encoding="utf-8",
            )

            result = extract_file(
                path,
                extraction_config("html"),
            )

            self.assertEqual(result.text, "Heading\nUseful text.")

    def test_xml_extracts_text_nodes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.xml"
            path.write_text(
                "<document><title>Title</title>"
                "<section>Body <emphasis>text</emphasis>.</section>"
                "</document>",
                encoding="utf-8",
            )

            result = extract_file(
                path,
                extraction_config("xml"),
            )

            self.assertEqual(result.text, "Title\nBody text.")

    def test_malformed_xml_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.xml"
            path.write_text("<document>", encoding="utf-8")

            with self.assertRaises(ExtractionError):
                extract_file(path, extraction_config("xml"))


class BinaryExtractionTests(unittest.TestCase):

    def test_pdf_text_is_extracted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.pdf"
            create_pdf(path)

            result = extract_file(
                path,
                extraction_config("pdf"),
            )

            self.assertIn("Hello PDF", result.text)
            self.assertEqual(result.extractor, "pdf")

    def test_docx_paragraphs_and_tables_are_extracted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.docx"
            document = Document()
            document.add_paragraph("Paragraph")
            table = document.add_table(rows=1, cols=2)
            table.cell(0, 0).text = "Cell 1"
            table.cell(0, 1).text = "Cell 2"
            document.save(path)

            result = extract_file(
                path,
                extraction_config("docx"),
            )

            self.assertEqual(
                result.text,
                "Paragraph\nCell 1\nCell 2",
            )

    def test_odt_text_is_extracted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.odt"
            document = OpenDocumentText()
            document.text.addElement(P(text="Hello ODT"))
            document.save(path)

            result = extract_file(
                path,
                extraction_config("odt"),
            )

            self.assertEqual(result.text, "Hello ODT")

    def test_rtf_text_is_extracted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.rtf"
            path.write_text(
                r"{\rtf1\ansi Hello \b RTF\b0}",
                encoding="utf-8",
            )

            result = extract_file(
                path,
                extraction_config("rtf"),
            )

            self.assertEqual(result.text, "Hello RTF")

    def test_corrupt_binary_documents_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cases = (
                ("bad.pdf", "pdf"),
                ("bad.docx", "docx"),
                ("bad.odt", "odt"),
            )

            for filename, extractor in cases:
                with self.subTest(extractor=extractor):
                    path = root / filename
                    path.write_bytes(b"not a valid document")

                    with self.assertRaises(ExtractionError):
                        extract_file(
                            path,
                            extraction_config(extractor),
                        )


class ConfigurationTests(unittest.TestCase):

    def test_disabled_format_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.pdf"
            create_pdf(path)

            with self.assertRaises(ExtractionError):
                extract_file(path, extraction_config("text"))

    def test_unsupported_extension_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "image.png"
            path.write_bytes(b"image")

            with self.assertRaises(ExtractionError):
                extract_file(path, extraction_config("text"))


class SQLiteExtractionTests(unittest.TestCase):

    def create_database(self, path):
        connection = sqlite3.connect(path)
        connection.execute(
            "CREATE TABLE notes (title TEXT, body TEXT, payload BLOB)"
        )
        connection.executemany(
            "INSERT INTO notes VALUES (?, ?, ?)",
            (
                ("First", "One", b"binary"),
                ("Second", "Two", b"binary"),
            ),
        )
        connection.commit()
        connection.close()

    def sqlite_config(self, path, columns=("title", "body")):
        return {
            "enabled": True,
            "max_rows_per_table": 10000,
            "databases": [{
                "path": str(path),
                "tables": ["notes"],
                "columns": list(columns),
            }],
        }

    def test_allowed_database_text_is_extracted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.sqlite"
            self.create_database(path)
            config = extraction_config(
                "sqlite",
                sqlite_config=self.sqlite_config(path),
            )

            result = extract_file(path, config)

            self.assertEqual(
                result.text,
                "notes:title:First\n"
                "notes:body:One\n"
                "notes:title:Second\n"
                "notes:body:Two",
            )

    def test_sqlite_is_disabled_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.sqlite"
            self.create_database(path)

            with self.assertRaises(ExtractionError):
                extract_file(
                    path,
                    extraction_config("sqlite"),
                )

    def test_database_must_be_explicitly_allowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.sqlite"
            self.create_database(path)
            config = extraction_config(
                "sqlite",
                sqlite_config={
                    "enabled": True,
                    "databases": [{
                        "path": str(Path(tmp) / "other.sqlite"),
                        "tables": ["notes"],
                        "columns": ["title"],
                    }],
                },
            )

            with self.assertRaises(ExtractionError):
                extract_file(path, config)

    def test_table_and_column_allowlists_are_enforced(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.sqlite"
            self.create_database(path)
            sqlite_config = self.sqlite_config(path)
            sqlite_config["databases"][0]["columns"] = ["missing"]
            config = extraction_config(
                "sqlite",
                sqlite_config=sqlite_config,
            )

            with self.assertRaises(ExtractionError):
                extract_file(path, config)

    def test_missing_allowed_table_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.sqlite"
            self.create_database(path)
            sqlite_config = self.sqlite_config(path)
            sqlite_config["databases"][0]["tables"] = ["missing"]
            config = extraction_config(
                "sqlite",
                sqlite_config=sqlite_config,
            )

            with self.assertRaises(ExtractionError):
                extract_file(path, config)

    def test_blob_columns_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.sqlite"
            self.create_database(path)
            config = extraction_config(
                "sqlite",
                sqlite_config=self.sqlite_config(
                    path,
                    columns=("payload",),
                ),
            )

            with self.assertRaises(ExtractionError):
                extract_file(path, config)

    def test_max_rows_per_table_is_applied(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.sqlite"
            self.create_database(path)
            sqlite_config = self.sqlite_config(path)
            sqlite_config["max_rows_per_table"] = 1
            config = extraction_config(
                "sqlite",
                sqlite_config=sqlite_config,
            )

            result = extract_file(path, config)

            self.assertNotIn("Second", result.text)


if __name__ == "__main__":
    unittest.main()

import hashlib
import io
import re
import sqlite3
import zipfile
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from xml.etree.ElementTree import ParseError

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring
from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from odf import teletype
from odf.opendocument import load as load_odt
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from striprtf.striprtf import rtf_to_text

from config import EXTRACTION_CONFIG, PROJECT_DIR


EXTRACTOR_VERSIONS = {
    "text": "1",
    "html": "1",
    "xml": "1",
    "pdf": "1",
    "docx": "1",
    "odt": "1",
    "rtf": "1",
    "sqlite": "1",
}

EXTENSION_EXTRACTORS = {
    ".txt": "text",
    ".md": "text",
    ".markdown": "text",
    ".json": "text",
    ".jsonl": "text",
    ".csv": "text",
    ".yaml": "text",
    ".yml": "text",
    ".toml": "text",
    ".py": "text",
    ".rs": "text",
    ".js": "text",
    ".ts": "text",
    ".sh": "text",
    ".sql": "text",
    ".html": "html",
    ".xml": "xml",
    ".pdf": "pdf",
    ".docx": "docx",
    ".odt": "odt",
    ".rtf": "rtf",
    ".db": "sqlite",
    ".sqlite": "sqlite",
    ".sqlite3": "sqlite",
}


class ExtractionError(Exception):
    pass


@dataclass(frozen=True)
class ExtractionResult:
    text: str
    extractor: str
    extractor_version: str
    file_hash: str


class _HTMLTextExtractor(HTMLParser):

    BLOCK_TAGS = {
        "address", "article", "aside", "blockquote", "br", "div",
        "footer", "h1", "h2", "h3", "h4", "h5", "h6", "header",
        "li", "main", "nav", "ol", "p", "section", "table", "td",
        "th", "tr", "ul",
    }

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.ignored_depth = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()

        if tag in {"script", "style"}:
            self.ignored_depth += 1
        elif tag in self.BLOCK_TAGS and not self.ignored_depth:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        tag = tag.lower()

        if tag in {"script", "style"} and self.ignored_depth:
            self.ignored_depth -= 1
        elif tag in self.BLOCK_TAGS and not self.ignored_depth:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.ignored_depth:
            self.parts.append(data)


def _normalize_text(text):
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\s+([,.!?;:)])", r"\1", text)

    return "\n".join(
        line.strip()
        for line in text.splitlines()
        if line.strip()
    )


def _extract_text(raw):
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ExtractionError("Invalid UTF-8 text") from error

    if "\x00" in text:
        raise ExtractionError("NUL bytes are not valid text")

    return text


def _extract_html(raw):
    parser = _HTMLTextExtractor()

    try:
        parser.feed(raw.decode("utf-8-sig"))
    except UnicodeDecodeError as error:
        raise ExtractionError("Invalid UTF-8 HTML") from error

    parser.close()
    return _normalize_text("".join(parser.parts))


def _extract_xml(raw):
    try:
        root = fromstring(raw)
    except (DefusedXmlException, ParseError, ValueError) as error:
        raise ExtractionError("Invalid XML") from error

    parts = [
        "".join(child.itertext())
        for child in root
    ]

    if not parts:
        parts = ["".join(root.itertext())]

    return _normalize_text("\n".join(parts))


def _extract_pdf(raw):
    try:
        reader = PdfReader(io.BytesIO(raw))

        if reader.is_encrypted:
            if reader.decrypt("") == 0:
                raise ExtractionError("Encrypted PDF requires a password")

        text = "\n".join(
            page.extract_text() or ""
            for page in reader.pages
        )
    except (PdfReadError, ValueError) as error:
        raise ExtractionError("Invalid PDF") from error

    return _normalize_text(text)


def _extract_docx(raw):
    try:
        document = Document(io.BytesIO(raw))
    except (PackageNotFoundError, ValueError, zipfile.BadZipFile) as error:
        raise ExtractionError("Invalid DOCX") from error

    parts = [paragraph.text for paragraph in document.paragraphs]

    for table in document.tables:
        for row in table.rows:
            parts.extend(cell.text for cell in row.cells)

    return _normalize_text("\n".join(parts))


def _extract_odt(raw):
    try:
        document = load_odt(io.BytesIO(raw))
        text = teletype.extractText(document.text)
    except (
        AttributeError,
        KeyError,
        OSError,
        ValueError,
        zipfile.BadZipFile,
    ) as error:
        raise ExtractionError("Invalid ODT") from error

    return _normalize_text(text)


def _extract_rtf(raw):
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")

    try:
        return _normalize_text(rtf_to_text(text))
    except (TypeError, ValueError) as error:
        raise ExtractionError("Invalid RTF") from error


def _resolve_configured_path(path):
    resolved = Path(path).expanduser()

    if not resolved.is_absolute():
        resolved = PROJECT_DIR / resolved

    return resolved.resolve()


def _quote_identifier(identifier):
    return '"' + identifier.replace('"', '""') + '"'


def _extract_sqlite(path, config):
    sqlite_config = config.get("sqlite", {})

    if not sqlite_config.get("enabled", False):
        raise ExtractionError("SQLite extraction is disabled")

    allowed_databases = sqlite_config.get("databases", [])
    resolved_path = path.resolve()
    database_config = next(
        (
            item
            for item in allowed_databases
            if _resolve_configured_path(item["path"]) == resolved_path
        ),
        None,
    )

    if database_config is None:
        raise ExtractionError("SQLite database is not explicitly allowed")

    tables = database_config.get("tables", [])
    columns = database_config.get("columns", [])

    if not tables or not columns:
        raise ExtractionError("SQLite table and column allowlists are required")

    max_rows = sqlite_config.get("max_rows_per_table", 10000)
    parts = []

    try:
        connection = sqlite3.connect(
            f"{resolved_path.as_uri()}?mode=ro",
            uri=True,
        )
        connection.execute("PRAGMA query_only = ON")

        try:
            for table in tables:
                quoted_table = _quote_identifier(table)
                table_exists = connection.execute(
                    "SELECT 1 FROM sqlite_master "
                    "WHERE type = 'table' AND name = ?",
                    (table,),
                ).fetchone()

                if table_exists is None:
                    raise ExtractionError(
                        f"Allowed table does not exist: {table}"
                    )

                actual_columns = {
                    row[1]
                    for row in connection.execute(
                        f"PRAGMA table_info({quoted_table})"
                    )
                }
                missing_columns = set(columns) - actual_columns

                if missing_columns:
                    missing = ", ".join(sorted(missing_columns))
                    raise ExtractionError(
                        f"Allowed columns do not exist: {missing}"
                    )

                quoted_columns = ", ".join(
                    _quote_identifier(column)
                    for column in columns
                )
                rows = connection.execute(
                    f"SELECT {quoted_columns} FROM {quoted_table} "
                    "LIMIT ?",
                    (max_rows,),
                )

                for row in rows:
                    if any(isinstance(value, bytes) for value in row):
                        raise ExtractionError(
                            "BLOB values are not supported"
                        )

                    parts.extend(
                        f"{table}:{column}:{value}"
                        for column, value in zip(columns, row)
                        if value is not None
                    )
        finally:
            connection.close()

    except sqlite3.Error as error:
        raise ExtractionError("Cannot read allowed SQLite database") from error

    return _normalize_text("\n".join(parts))


def extract_file(filepath, config=None):
    if config is None:
        config = EXTRACTION_CONFIG
    path = Path(filepath)
    suffix = path.suffix.lower()
    extractor = EXTENSION_EXTRACTORS.get(suffix)

    if extractor is None:
        raise ExtractionError(f"Unsupported file extension: {suffix}")

    enabled_formats = config.get("enabled_formats", [])

    if extractor not in enabled_formats:
        raise ExtractionError(
            f"Extractor is disabled for {suffix}: {extractor}"
        )

    try:
        raw = path.read_bytes()
    except OSError as error:
        raise ExtractionError("Cannot read file") from error

    if extractor == "text":
        text = _extract_text(raw)
    elif extractor == "html":
        text = _extract_html(raw)
    elif extractor == "xml":
        text = _extract_xml(raw)
    elif extractor == "pdf":
        text = _extract_pdf(raw)
    elif extractor == "docx":
        text = _extract_docx(raw)
    elif extractor == "odt":
        text = _extract_odt(raw)
    elif extractor == "rtf":
        text = _extract_rtf(raw)
    elif extractor == "sqlite":
        text = _extract_sqlite(path, config)
    else:
        raise ExtractionError(f"Unknown extractor: {extractor}")

    if not text.strip():
        raise ExtractionError("No text was extracted")

    return ExtractionResult(
        text=text,
        extractor=extractor,
        extractor_version=EXTRACTOR_VERSIONS[extractor],
        file_hash=hashlib.sha256(raw).hexdigest(),
    )


import os
import re
from fnmatch import fnmatchcase
from pathlib import Path

from tqdm import tqdm
from config import EXCLUDE_PATTERNS, PROJECT_DIR, SCAN_DIRS, SCAN_ROOTS
from extraction import ExtractionError, extract_file


CACHE_TOOLCHAIN_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    ".cache",
    "cache",
    "caches",
    ".cargo",
    ".rustup",
    ".npm",
    ".nvm",
    ".sdkman",
    ".gradle",
    ".m2",
    ".local",
    "site-packages",
    "dist-packages",
    "target",
    "build",
    ".tox",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".idea",
    ".vscode",
    ".ssh",
    ".gnupg",
    ".aws",
    ".kube",
    ".ollama",
    "skills",
    "android",
    "sdk",
    "build-tools",
    "platforms",
    "system-images",
    "ndk",
    "cmdline-tools",
    "arduino",
    "docs",
    "doc",
    "html",
    "doxygen",
    "javadoc",
    "site",
    "examples",
    "third_party",
    "third-party",
    "vendor",
    "chroma_db",
    "dist",
    "obj",
    "out"
}

ALLOWED_HIDDEN_DIRS = set()

TOOLCHAIN_DIR_PREFIXES = (
    "esp-idf",
)

PERSONAL_EXTENSIONS = {
    ".md", ".markdown", ".txt",
    ".pdf", ".docx", ".odt", ".rtf",
    ".json", ".jsonl", ".html",
    ".csv", ".xml",
    ".yaml", ".yml", ".toml",
    ".py", ".rs", ".js", ".ts",
    ".sh", ".sql",
    ".db", ".sqlite", ".sqlite3",
}

LOG_CONTENT_EXTENSIONS = {
    ".md", ".markdown", ".txt", ".rtf",
    ".json", ".jsonl", ".html", ".csv", ".xml",
    ".yaml", ".yml", ".toml",
    ".py", ".rs", ".js", ".ts", ".sh", ".sql",
}

LOG_DIRS = {
    "log",
    "logs",
    "logging"
}

JUNK_FILENAME_PATTERN = re.compile(
    r"(?:"
    r"(?:license|licence|copying|notice|authors|contributors|changelog|copyright)"
    r"(?:[._-].*)?"
    r"|cmakelists\.txt"
    r"|makefile(?:\..*)?"
    r"|.*\.cmake"
    r"|package\.xml"
    r"|androidmanifest\.xml"
    r"|keywords\.txt"
    r"|.*[.-]gdb\.py"
    r"|ci\.yml"
    r"|idf_component\.yml"
    r"|syscfg\.yml"
    r"|pkg\.yml"
    r"|\.build-test-rules\.yml"
    r"|partitions(?:_.*)?\.csv"
    r"|(?:verified_contents|entries|state|plugin)\.json"
    r"|strings\.xml"
    r"|dimens(?:_.*)?\.xml"
    r"|donottranslate-.*\.xml"
    r"|(?:colors|attrs|ids|bools|integers|arrays)\.xml"
    r"|styles(?:_.*)?\.xml"
    r"|.*\.min\.js"
    r"|jquery(?:\..*)?\.js"
    r"|menu(?:data)?\.js"
    r"|search(?:data)?\.js"
    r"|annotated\.html"
    r"|classes\.html"
    r"|files\.html"
    r"|functions(?:_.*)?\.html"
    r"|pages\.html"
    r"|md_.*\.html"
    r"|.*_8h_source\.html"
    r"|.*-members\.html"
    r"|(?:loaderror|nodomain)\.html"
    r")",
    re.IGNORECASE,
)

LOG_NAME_PATTERN = re.compile(
    r"(?:"
    r"\.log(?:\.|$)"
    r"|(?:^|[_-])log(?:[_.-]|$)"
    r")",
    re.IGNORECASE
)

TIMESTAMP_PATTERN = re.compile(
    r"(?:"
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}"
    r"|"
    r"\d{2}:\d{2}:\d{2}(?:\.\d+)?"
    r")"
)

LOG_LEVEL_PATTERN = re.compile(
    r"(?:"
    r"\[(?:TRACE|DEBUG|INFO|WARN(?:ING)?|ERROR|FATAL)\]"
    r"|"
    r"\b(?:TRACE|DEBUG|INFO|WARN(?:ING)?|ERROR|FATAL)\b"
    r")",
    re.IGNORECASE
)

LOG_LEVEL_PREFIX_PATTERN = re.compile(
    r"^\s*(?:"
    r"\[(?:TRACE|DEBUG|INFO|WARN(?:ING)?|ERROR|FATAL)\]"
    r"|"
    r"(?:TRACE|DEBUG|INFO|WARN(?:ING)?|ERROR|FATAL)\b"
    r")",
    re.IGNORECASE
)

STACK_TRACE_PATTERN = re.compile(
    r"(?:"
    r"^\s*(?:at|traceback|caused by)\b"
    r"|"
    r"\b(?:exception|error):"
    r")",
    re.IGNORECASE | re.MULTILINE
)


def is_cache_toolchain_directory(name):
    lowered = name.lower()

    return (
        lowered in {
            directory.lower()
            for directory in CACHE_TOOLCHAIN_DIRS
        }
        or lowered.startswith(TOOLCHAIN_DIR_PREFIXES)
    )


def is_hidden_directory(name):
    return (
        name.startswith(".")
        and name.lower() not in {
            directory.lower()
            for directory in ALLOWED_HIDDEN_DIRS
        }
    )


def is_project_directory(path):
    return os.path.abspath(path) == str(PROJECT_DIR)


def is_excluded_path(filepath):
    normalized = os.path.abspath(filepath).replace(os.sep, "/")
    candidates = (normalized, normalized + "/")

    return any(
        fnmatchcase(candidate, pattern)
        for candidate in candidates
        for pattern in EXCLUDE_PATTERNS
    )


def is_junk_filename(name):
    return bool(JUNK_FILENAME_PATTERN.fullmatch(name))


def is_log_directory(name):
    return name.lower() in LOG_DIRS


def has_log_filename(name):
    return bool(LOG_NAME_PATTERN.search(name))


def has_personal_extension(filepath):
    return Path(filepath).suffix.lower() in PERSONAL_EXTENSIONS


def has_log_content(filepath):
    if Path(filepath).suffix.lower() not in LOG_CONTENT_EXTENSIONS:
        return False

    try:
        with open(filepath, "r", encoding="utf-8-sig") as file:
            sample = file.read(64 * 1024)

    except (UnicodeDecodeError, PermissionError, OSError):
        return False

    lines = [
        line.strip()
        for line in sample.splitlines()
        if line.strip()
    ]

    if not lines:
        return False

    timestamp_lines = sum(
        bool(TIMESTAMP_PATTERN.search(line))
        for line in lines
    )
    level_lines = sum(
        bool(LOG_LEVEL_PATTERN.search(line))
        for line in lines
    )
    formatted_level_lines = sum(
        bool(LOG_LEVEL_PREFIX_PATTERN.match(line))
        for line in lines
    )
    stack_trace_lines = len(STACK_TRACE_PATTERN.findall(sample))

    return (
        timestamp_lines >= 3
        or (
            timestamp_lines >= 2
            and level_lines >= 2
        )
        or formatted_level_lines >= 3
        or (
            timestamp_lines >= 1
            and stack_trace_lines >= 3
        )
    )


def is_log_file(filepath):
    return (
        has_log_filename(os.path.basename(filepath))
        or has_log_content(filepath)
    )


# ==========================================
# CHECK IF FILE IS READABLE
# ==========================================

def is_readable(filepath):

    try:
        result = extract_file(filepath)
        return bool(result.text.strip())

    except ExtractionError:
        return False


# ==========================================
# DISCOVER FILES
# ==========================================

def discover_files():

    candidate_files = []
    readable_files = []

    total_size = 0
    readable_size = 0
    scanned = 0
    log_files = 0
    unreadable_files = 0
    cache_directories = 0
    hidden_directories = 0
    project_directories = 0
    log_directories = 0
    unsupported_files = 0
    junk_files = 0
    excluded_paths = 0

    print("\nScanning configured directories:\n")

    for folder in SCAN_DIRS:
        print(f" - {folder}")

    def handle_error(error):
        tqdm.write(
            f"Cannot access: {error.filename}"
        )

    # --------------------------------------
    # PHASE 1: FIND ALL FILE PATHS
    # --------------------------------------

    print("PHASE 1: Discovering files...\n")

    with tqdm(
        desc="Discovering",
        unit="file"
    ) as progress:

        for scan_dir in SCAN_DIRS:

            if not scan_dir.is_dir():
                print(f"Directory not found: {scan_dir}")
                continue

            for root, dirs, files in os.walk(
                scan_dir,
                topdown=True,
                onerror=handle_error,
                followlinks=False
            ):

                if is_project_directory(root):
                    dirs[:] = []
                    files[:] = []
                    continue

                kept_dirs = []

                for directory in dirs:
                    directory_path = os.path.join(root, directory)

                    if os.path.islink(directory_path):
                        continue

                    if is_project_directory(directory_path):
                        project_directories += 1
                        continue

                    if is_excluded_path(directory_path):
                        excluded_paths += 1
                        continue

                    if is_hidden_directory(directory):
                        hidden_directories += 1
                        continue

                    if is_cache_toolchain_directory(directory):
                        cache_directories += 1
                        continue

                    if is_log_directory(directory):
                        log_directories += 1
                        continue

                    kept_dirs.append(directory)

                dirs[:] = kept_dirs

                for filename in files:

                    filepath = os.path.join(root, filename)

                    progress.update(1)

                    if os.path.islink(filepath):
                        continue

                    if is_excluded_path(filepath):
                        excluded_paths += 1
                        continue

                    try:
                        if not os.path.isfile(filepath):
                            continue
                    except OSError:
                        continue

                    if not has_personal_extension(filepath):
                        unsupported_files += 1
                        continue

                    if is_junk_filename(filename):
                        junk_files += 1
                        continue

                    if is_log_file(filepath):
                        log_files += 1
                        continue

                    try:
                        file_size = os.path.getsize(filepath)
                    except OSError:
                        continue

                    candidate_files.append(os.path.abspath(filepath))
                    total_size += file_size
                    scanned += 1



    print(f"\nDiscovered {scanned} candidate files.\n")

    # --------------------------------------
    # PHASE 2: CHECK READABLE FILES
    # --------------------------------------

    print("PHASE 2: Checking readable files...\n")

    for filepath in tqdm(
        candidate_files,
        desc="Checking",
        unit="file"
    ):

        if not is_readable(filepath):
            unreadable_files += 1
            continue

        readable_files.append(filepath)
        readable_size += os.path.getsize(filepath)

    # Remove duplicate paths
    readable_files = sorted(set(readable_files))

    # --------------------------------------
    # SCAN REPORT
    # --------------------------------------

    print("\n========== SCAN COMPLETE ==========")
    print(f"Candidate files:        {scanned}")
    print(f"Readable data files:    {len(readable_files)}")
    print(f"Log files skipped:      {log_files}")
    print(f"Unreadable files:       {unreadable_files}")
    print(f"Hidden dirs skipped:    {hidden_directories}")
    print(f"Cache/toolchain dirs:   {cache_directories}")
    print(f"Project dirs skipped:   {project_directories}")
    print(f"Log dirs skipped:       {log_directories}")
    print(f"Junk filenames skipped: {junk_files}")
    print(f"Unsupported files:      {unsupported_files}")
    print(f"Configured paths skipped: {excluded_paths}")

    print("-----------------------------------")
    print(f"Total size scanned:     {format_size(total_size)}")
    print(f"Files to index size:    {format_size(readable_size)}")
    print("===================================\n")

    return readable_files


# ==========================================
# LOAD ONE FILE AT A TIME
# ==========================================

def load_file(filepath):

    try:
        result = extract_file(filepath)

        physical_path = os.path.abspath(filepath)

        return {
            "filename": os.path.basename(filepath),
            "path": logical_path(physical_path),
            "physical_path": physical_path,
            "content": result.text,
            "file_hash": result.file_hash,
            "extractor": result.extractor,
            "extractor_version": result.extractor_version,
        }

    except ExtractionError:
        return None


def logical_path(filepath):
    absolute = Path(filepath).resolve()
    matches = []

    for root in SCAN_ROOTS:
        root_path = root.path.resolve()

        if absolute == root_path or root_path in absolute.parents:
            matches.append((len(root_path.parts), root, root_path))

    if not matches:
        return absolute.as_posix()

    _, root, root_path = max(matches, key=lambda item: item[0])
    relative = absolute.relative_to(root_path)
    return (Path(root.name) / relative).as_posix()


def format_size(size_bytes):

    for unit in ["B", "KB", "MB", "GB", "TB"]:

        if size_bytes < 1024:
            return f"{size_bytes:.2f} {unit}"

        size_bytes /= 1024

    return f"{size_bytes:.2f} PB"
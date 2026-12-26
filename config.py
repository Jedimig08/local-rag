import tomllib
from dataclasses import dataclass
from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parent
CONFIG_PATH = PROJECT_DIR / "config.toml"


def load_config(path=CONFIG_PATH):
    with open(path, "rb") as file:
        return tomllib.load(file)


def resolve_project_path(path):
    resolved = Path(path).expanduser()

    if not resolved.is_absolute():
        resolved = PROJECT_DIR / resolved

    return resolved


@dataclass(frozen=True)
class ScanRoot:
    name: str
    path: Path


def parse_scan_roots(entries):
    roots = []
    seen_names = set()

    for entry in entries:
        if isinstance(entry, str):
            path = Path(entry).expanduser()
            name = path.name
        else:
            path = Path(entry["path"]).expanduser()
            name = entry["name"]

        if (
            not isinstance(name, str)
            or not name.strip()
            or "/" in name
            or "\\" in name
            or name in {".", ".."}
        ):
            raise ValueError(f"Invalid scan root name: {name!r}")

        if name in seen_names:
            raise ValueError(f"Duplicate scan root name: {name!r}")

        seen_names.add(name)
        roots.append(ScanRoot(name=name, path=path))

    return roots


CONFIG = load_config()

SCAN_ROOTS = parse_scan_roots(CONFIG["scan_dirs"])
SCAN_DIRS = [root.path for root in SCAN_ROOTS]
EXCLUDE_PATTERNS = CONFIG.get("exclude_patterns", [])

EMBEDDING_MODEL = CONFIG["models"]["embedding"]
CHAT_MODEL = CONFIG["models"]["chat"]

DB_PATH = resolve_project_path(CONFIG["database"]["path"])
COLLECTION_NAME = CONFIG["database"]["collection"]

CHUNK_SIZE = CONFIG["indexing"]["chunk_size"]
CHUNK_OVERLAP = CONFIG["indexing"]["chunk_overlap"]
BATCH_SIZE = CONFIG["indexing"]["batch_size"]

TOP_K = CONFIG["rag"]["top_k"]
CONTEXT_TOKEN_BUDGET = CONFIG["rag"]["context_token_budget"]
MAX_ANSWER_TOKENS = CONFIG["rag"]["max_answer_tokens"]

EXTRACTION_CONFIG = CONFIG.get("extraction", {})

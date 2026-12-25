import tomllib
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


CONFIG = load_config()

SCAN_DIRS = [
    Path(folder).expanduser()
    for folder in CONFIG["scan_dirs"]
]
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

"""Run local-rag indexing on Google Colab using only the standard library."""

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath


PROJECT_DIR = Path(__file__).resolve().parent
LOCAL_DATASET = Path("/content/dataset")
LOCAL_DB = PROJECT_DIR / "chroma_db"
EXAMPLE_CONFIG = PROJECT_DIR / "config.example.toml"
COLAB_CONFIG = PROJECT_DIR / "config.toml"
LOCAL_RESULTS = PROJECT_DIR / "local-rag-results.zip"


def get_chat_model(example_config_path=EXAMPLE_CONFIG):
    with open(example_config_path, "rb") as file:
        data = tomllib.load(file)
    return data["models"]["chat"]


CHAT_MODEL = get_chat_model()


def describe_dataset(dataset_dir):
    files = [
        path
        for path in dataset_dir.rglob("*")
        if path.is_file()
    ]
    size = sum(path.stat().st_size for path in files)
    return len(files), size


def copy_dataset(source, destination):
    source = source.resolve()
    destination = destination.resolve()

    if (
        source == destination
        or source in destination.parents
        or destination in source.parents
    ):
        raise RuntimeError(
            "Dataset destination must not be the source or inside it."
        )

    if not source.is_dir():
        raise RuntimeError(f"Dataset directory not found: {source}")

    if destination.exists():
        if destination.is_dir() and not destination.is_symlink():
            shutil.rmtree(destination)
        else:
            destination.unlink()

    shutil.copytree(source, destination, symlinks=False)


def _validate_zip_entry(info):
    path = PurePosixPath(info.filename)

    if path.is_absolute() or ".." in path.parts:
        raise RuntimeError(f"Unsafe zip entry: {info.filename}")

    mode = info.external_attr >> 16
    if stat.S_ISLNK(mode):
        raise RuntimeError(f"Symlink zip entry is not allowed: {info.filename}")

    if not (
        info.filename == "config.toml"
        or path.parts[0] == "chroma_db"
    ):
        raise RuntimeError(f"Unexpected zip entry: {info.filename}")


def restore_previous_index(zip_path, database_path):
    zip_path = Path(zip_path)
    database_path = Path(database_path)

    if not zip_path.is_file():
        return False

    with zipfile.ZipFile(zip_path) as archive:
        entries = archive.infolist()
        for entry in entries:
            _validate_zip_entry(entry)

        if not any(
            entry.filename == "chroma_db/"
            or entry.filename.startswith("chroma_db/")
            for entry in entries
        ):
            raise RuntimeError("Results zip has no chroma_db directory.")

        with tempfile.TemporaryDirectory(
            dir=database_path.parent
        ) as temp_dir:
            archive.extractall(temp_dir)
            restored = Path(temp_dir) / "chroma_db"

            if database_path.exists():
                if database_path.is_dir() and not database_path.is_symlink():
                    shutil.rmtree(database_path)
                else:
                    database_path.unlink()

            shutil.move(str(restored), str(database_path))

    return True


def _format_toml_value(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, list):
        if value and all(isinstance(item, dict) for item in value):
            items = []
            for item in value:
                pairs = ", ".join(
                    f"{k} = {_format_toml_value(v)}"
                    for k, v in item.items()
                )
                items.append(f"    {{ {pairs} }}")
            return "[\n" + ",\n".join(items) + "\n]"
        return "[" + ", ".join(_format_toml_value(item) for item in value) + "]"
    raise TypeError(f"Unsupported TOML value type: {type(value).__name__}")


def _render_toml_table(table, prefix=None):
    lines = []
    subtables = []

    for key, value in table.items():
        if isinstance(value, dict):
            subtables.append((key, value))
        else:
            lines.append(f"{key} = {_format_toml_value(value)}")

    for key, value in subtables:
        section = f"{prefix}.{key}" if prefix else key
        if lines:
            lines.append("")
        lines.append(f"[{section}]")
        lines.extend(_render_toml_table(value, prefix=section))

    return lines


def render_config(example_config_path=EXAMPLE_CONFIG):
    with open(example_config_path, "rb") as file:
        data = tomllib.load(file)

    data["scan_dirs"] = [
        {"name": "dataset", "path": "/content/dataset"},
    ]
    data["exclude_patterns"] = []
    data.setdefault("indexing", {})["batch_size"] = 128

    return "\n".join(_render_toml_table(data)) + "\n"


def write_config(path=COLAB_CONFIG):
    Path(path).write_text(render_config(), encoding="utf-8")


def remove_database(database_path=LOCAL_DB):
    database_path = Path(database_path)

    if database_path.exists():
        if database_path.is_dir() and not database_path.is_symlink():
            shutil.rmtree(database_path)
        else:
            database_path.unlink()


def install_dependencies():
    if shutil.which("uv") is None:
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "--quiet", "uv"],
            check=True,
        )

    subprocess.run(
        ["uv", "sync", "--python", "3.11"],
        cwd=PROJECT_DIR,
        check=True,
    )


def install_ollama():
    if shutil.which("zstd") is None:
        subprocess.run(["apt-get", "update", "-qq"], check=True)
        subprocess.run(["apt-get", "install", "-y", "-qq", "zstd"], check=True)

    subprocess.run(
        [
            "curl",
            "-fsSL",
            "https://ollama.com/download/ollama-linux-amd64.tar.zst",
            "-o",
            "/tmp/ollama.tar.zst",
        ],
        check=True,
    )
    subprocess.run(
        [
            "zstd",
            "-d",
            "-f",
            "/tmp/ollama.tar.zst",
            "-o",
            "/tmp/ollama.tar",
        ],
        check=True,
    )
    subprocess.run(
        ["tar", "-C", "/usr/local", "-xf", "/tmp/ollama.tar"],
        check=True,
    )


def start_ollama():
    process = subprocess.Popen(
        ["ollama", "serve"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    for _ in range(30):
        try:
            with urllib.request.urlopen(
                "http://127.0.0.1:11434/api/version",
                timeout=1,
            ):
                return process
        except OSError:
            time.sleep(1)

    process.terminate()
    raise RuntimeError("Ollama server did not become ready.")


def pull_model(model):
    subprocess.run(["ollama", "pull", model], check=True)


def run_indexer():
    subprocess.run(
        [
            "uv",
            "run",
            "python",
            "build_database.py",
            "--yes",
            "--prune-missing",
        ],
        cwd=PROJECT_DIR,
        check=True,
    )


def create_results_zip(
    zip_path,
    database_path=LOCAL_DB,
    config_path=COLAB_CONFIG,
):
    zip_path = Path(zip_path)
    database_path = Path(database_path)
    config_path = Path(config_path)

    if not database_path.is_dir():
        raise RuntimeError(f"Index database not found: {database_path}")

    if zip_path.exists():
        zip_path.unlink()

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(database_path.rglob("*")):
            if path.is_file() and not path.is_symlink():
                arcname = Path("chroma_db") / path.relative_to(database_path)
                archive.write(path, arcname)

        archive.write(config_path, "config.toml")


def save_results(zip_path, drive_dir):
    target = Path(drive_dir) / "local-rag-results.zip"
    target.parent.mkdir(parents=True, exist_ok=True)

    fd, temp_name = tempfile.mkstemp(
        dir=target.parent,
        prefix=".local-rag-results-",
        suffix=".zip.tmp",
    )
    os.close(fd)
    temp_path = Path(temp_name)

    try:
        shutil.copy2(zip_path, temp_path)
        os.replace(temp_path, target)
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise

    return target


def download_results(zip_path):
    try:
        from google.colab import files
    except ImportError:
        return

    files.download(str(zip_path))


def run_colab(
    drive_dir,
    fresh_index=False,
    with_chat_model=False,
    download_results_enabled=True,
):
    drive_dir = Path(drive_dir)
    dataset_dir = drive_dir / "dataset"
    results_zip = drive_dir / "local-rag-results.zip"

    file_count, dataset_size = describe_dataset(dataset_dir)
    print(f"Dataset files: {file_count}")
    print(f"Dataset size: {dataset_size} bytes")

    if file_count == 0:
        raise RuntimeError(f"Dataset directory contains no files: {dataset_dir}")

    copy_dataset(dataset_dir, LOCAL_DATASET)

    if fresh_index:
        remove_database()
    else:
        restore_previous_index(results_zip, LOCAL_DB)

    write_config()
    install_dependencies()
    install_ollama()
    ollama_process = start_ollama()

    try:
        pull_model("all-minilm")

        if with_chat_model:
            pull_model(get_chat_model())

        run_indexer()
    finally:
        ollama_process.terminate()
        try:
            ollama_process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            ollama_process.kill()

    create_results_zip(LOCAL_RESULTS, LOCAL_DB)
    saved_zip = save_results(LOCAL_RESULTS, drive_dir)

    if download_results_enabled:
        download_results(saved_zip)

    return saved_zip

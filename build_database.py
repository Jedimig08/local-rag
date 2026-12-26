import argparse
import sys
import tempfile
from pathlib import Path

from dataset import discover_files
from indexer import index_files, prune_missing


def create_index_report(files):
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        prefix="simple-rag-index-",
        suffix=".txt",
        delete=False,
    ) as report:
        report.write(f"Files selected for indexing: {len(files)}\n")
        for filepath in files:
            report.write(f"{filepath}\n")

        return Path(report.name)


def remove_index_report(report_path):
    try:
        report_path.unlink(missing_ok=True)
    except OSError as error:
        print(f"Could not remove temporary report {report_path}: {error}")


def confirm_indexing():
    while True:
        answer = input("Start indexing? [y/n]: ").strip().lower()

        if answer in {"y", "n"}:
            return answer == "y"

        print("Please enter 'y' or 'n'.")


def main(argv=None):

    parser = argparse.ArgumentParser(
        description="Index configured dataset directories."
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Skip the indexing confirmation prompt",
    )
    parser.add_argument(
        "--prune-missing",
        action="store_true",
        help="Delete chunks for files removed from configured roots",
    )
    parser.add_argument(
        "--force-prune",
        action="store_true",
        help="Bypass prune safety limits when deleting missing chunks",
    )

    if argv is None:
        argv = (
            sys.argv[1:]
            if Path(sys.argv[0]).name == "build_database.py"
            else []
        )

    args = parser.parse_args(argv)

    # PHASE 1: Discover readable files
    files = discover_files()

    if not files:
        print("No readable files found.")
        return 1

    report_path = create_index_report(files)
    print(f"Temporary index report: {report_path}")

    if not args.yes and not confirm_indexing():
        remove_index_report(report_path)
        print("Indexing cancelled.")
        return 0

    # PHASE 2: Send files to the indexer
    try:
        failed = index_files(files)
    finally:
        remove_index_report(report_path)

    if args.prune_missing and failed == 0:
        if args.force_prune:
            prune_missing(files, force=True)
        else:
            prune_missing(files)

    return 0


if __name__ == "__main__":
    sys.exit(main())
    
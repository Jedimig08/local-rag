from dataset import discover_files
from indexer import index_files


def main():

    # PHASE 1: Discover readable files
    files = discover_files()

    if not files:
        print("No readable files found.")
        return

    # PHASE 2: Send files to the indexer
    index_files(files)


if __name__ == "__main__":
    main()
    
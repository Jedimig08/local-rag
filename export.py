import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from tqdm import tqdm

from dataset import discover_files, format_size, SCAN_DIRS

USB_FOLDER_NAME = "rag-dataset"

REMOVABLE_ROOTS = (
    Path("/run/media") / os.environ.get("USER", ""),
    Path("/media") / os.environ.get("USER", ""),
    Path("/media"),
)


def collect_usb_mounts(devices, from_usb=False):
    mounts = []

    for device in devices:

        is_usb = from_usb or device.get("tran") == "usb"
        mountpoint = device.get("mountpoint")

        if is_usb and mountpoint:
            mounts.append(Path(mountpoint))

        mounts.extend(
            collect_usb_mounts(device.get("children") or [], is_usb)
        )

    return mounts


def find_usb_mountpoints():
    mounts = []

    try:
        result = subprocess.run(
            ["lsblk", "-J", "-o", "TRAN,MOUNTPOINT"],
            check=True,
            capture_output=True,
            text=True,
        )
        devices = json.loads(result.stdout)["blockdevices"]

    except (OSError, subprocess.CalledProcessError, ValueError, KeyError):
        devices = []

    for mount in collect_usb_mounts(devices):
        if mount not in mounts:
            mounts.append(mount)

    for root in REMOVABLE_ROOTS:

        if not root.is_dir():
            continue

        try:
            candidates = list(root.iterdir())
        except OSError:
            continue

        for candidate in candidates:
            if candidate.is_mount() and candidate not in mounts:
                mounts.append(candidate)

    return mounts


def select_usb_mount(explicit=None):

    if explicit:
        mount = Path(explicit).expanduser().resolve()

        if not mount.is_dir():
            raise RuntimeError(f"USB path is not a directory: {mount}")

    else:
        mounts = [
            mount
            for mount in find_usb_mountpoints()
            if mount.is_dir() and os.access(mount, os.W_OK)
        ]

        if not mounts:
            raise RuntimeError("No mounted USB drive found.")

        if len(mounts) > 1:
            choices = ", ".join(str(mount) for mount in mounts)
            raise RuntimeError(
                f"Multiple USB drives found: {choices}. "
                "Choose one with --usb."
            )

        mount = mounts[0]

    return mount


def warn_if_inside_scan_dir(destination):

    for scan_dir in SCAN_DIRS:
        if destination == scan_dir or scan_dir in destination.parents:
            print(
                "Warning: destination is inside a scanned directory; "
                "future scans may include exported files."
            )
            return


def select_destination(usb=None, local_dir=None):

    if local_dir:
        destination = Path(local_dir).expanduser().resolve()
        destination.mkdir(parents=True, exist_ok=True)
    else:
        explicit = usb if usb not in (None, "auto") else None
        destination = select_usb_mount(explicit) / USB_FOLDER_NAME

    warn_if_inside_scan_dir(destination)
    return destination


def relative_destination(filepath):
    path = Path(filepath)

    try:
        return path.relative_to(Path.home())
    except ValueError:
        return Path(*path.parts[1:])


def copy_files(files, destination, dry_run=False):
    copied = 0
    unchanged = 0
    failed = 0
    copied_bytes = 0

    with tqdm(
        total=len(files),
        desc="Copying",
        unit="file"
    ) as progress:

        for filepath in files:

            try:
                source = Path(filepath)
                target = destination / relative_destination(source)
                source_size = source.stat().st_size

                if not dry_run and target.exists():
                    same_size = target.stat().st_size == source_size
                    same_time = (
                        target.stat().st_mtime == source.stat().st_mtime
                    )

                    if same_size and same_time:
                        unchanged += 1
                        progress.update(1)
                        continue

                if not dry_run:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, target)

                copied += 1
                copied_bytes += source_size

            except (OSError, shutil.Error) as error:
                failed += 1
                tqdm.write(f"Failed: {filepath} - {error}")

            progress.update(1)

    return copied, unchanged, failed, copied_bytes


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Export filtered personal files to a USB drive or local "
            "directory."
        )
    )
    destination_options = parser.add_mutually_exclusive_group()
    destination_options.add_argument(
        "--usb",
        nargs="?",
        const="auto",
        default=None,
        metavar="PATH",
        help="export to a USB drive (auto-detected when omitted)"
    )
    destination_options.add_argument(
        "--dir",
        dest="local_dir",
        metavar="PATH",
        help="export to a local directory"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Discover and report files without copying"
    )

    if len(sys.argv) == 1:
        parser.print_help()
        return

    args = parser.parse_args()

    try:
        destination = select_destination(args.usb, args.local_dir)
    except RuntimeError as error:
        print(f"Cannot select destination: {error}")
        return

    files = discover_files()

    if not files:
        print("No files found to export.")
        return

    print(f"\nExport destination: {destination}")
    if args.dry_run:
        print("Dry run: no files will be copied.\n")

    copied, unchanged, failed, copied_bytes = copy_files(
        files,
        destination,
        dry_run=args.dry_run
    )

    print("\n========== EXPORT COMPLETE ==========")
    print(f"Files copied:     {copied}")
    print(f"Already present:  {unchanged}")
    print(f"Failed files:     {failed}")
    print(f"Copied size:      {format_size(copied_bytes)}")
    print(f"Destination:      {destination}")
    print("=====================================\n")


if __name__ == "__main__":
    main()

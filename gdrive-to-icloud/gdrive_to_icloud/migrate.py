"""Command-line entry point that orchestrates the Google Drive -> iCloud migration.

Flow:
  1. Authenticate to both services.
  2. Walk the Google Drive tree (folders first).
  3. For each item: create the folder in iCloud, or download the file locally
     and upload it.
  4. Record progress in a JSON manifest so re-runs skip completed items.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from dataclasses import asdict
from typing import Optional

from .gdrive import GoogleDriveClient
from .icloud import ICloudDriveClient


class Manifest:
    """Tracks which Drive file IDs have already been migrated (resumability)."""

    def __init__(self, path: str):
        self.path = path
        self.done: dict[str, dict] = {}
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as fh:
                    self.done = json.load(fh)
            except (json.JSONDecodeError, OSError):
                self.done = {}

    def is_done(self, file_id: str) -> bool:
        return file_id in self.done

    def mark(self, file_id: str, info: dict) -> None:
        self.done[file_id] = info
        self._flush()

    def _flush(self) -> None:
        tmp = f"{self.path}.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.done, fh, indent=2)
        os.replace(tmp, self.path)


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="gdrive-to-icloud",
        description="Migrate files and folders from Google Drive to iCloud Drive.",
    )
    p.add_argument(
        "--credentials",
        default="credentials.json",
        help="Path to Google OAuth client secrets JSON (default: credentials.json).",
    )
    p.add_argument(
        "--token",
        default="token.json",
        help="Where to cache the Google OAuth token (default: token.json).",
    )
    p.add_argument(
        "--apple-id",
        default=os.environ.get("ICLOUD_APPLE_ID"),
        help="Your Apple ID email (or set ICLOUD_APPLE_ID).",
    )
    p.add_argument(
        "--source-folder",
        default=None,
        help="Name of a top-level Drive folder to migrate. Omit to migrate all of My Drive.",
    )
    p.add_argument(
        "--dest-folder",
        default="Google Drive Migration",
        help="Destination folder inside iCloud Drive (default: 'Google Drive Migration').",
    )
    p.add_argument(
        "--manifest",
        default="migration_manifest.json",
        help="Progress file for resumable runs (default: migration_manifest.json).",
    )
    p.add_argument(
        "--work-dir",
        default=None,
        help="Directory for temporary downloads (default: a system temp dir).",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="List what would be migrated without downloading or uploading.",
    )
    return p


def run(argv: Optional[list[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)

    if not args.dry_run and not args.apple_id:
        print("error: --apple-id is required (or set ICLOUD_APPLE_ID).", file=sys.stderr)
        return 2

    print("Authenticating with Google Drive...")
    gdrive = GoogleDriveClient(args.credentials, args.token)
    root_id = gdrive.resolve_folder_id(args.source_folder)

    icloud: Optional[ICloudDriveClient] = None
    if not args.dry_run:
        print("Authenticating with iCloud...")
        icloud = ICloudDriveClient(args.apple_id)

    manifest = Manifest(args.manifest)
    dest_root = args.dest_folder.strip("/")

    work_dir = args.work_dir or tempfile.mkdtemp(prefix="gdrive2icloud_")
    os.makedirs(work_dir, exist_ok=True)

    counts = {"folders": 0, "files": 0, "skipped": 0, "errors": 0}

    for item in gdrive.walk(root_id):
        remote_path = f"{dest_root}/{item.rel_path}" if dest_root else item.rel_path

        if item.is_folder:
            counts["folders"] += 1
            print(f"[folder] {remote_path}")
            if not args.dry_run:
                assert icloud is not None
                icloud.ensure_folder(remote_path)
            continue

        if manifest.is_done(item.id):
            counts["skipped"] += 1
            continue

        if args.dry_run:
            counts["files"] += 1
            print(f"[file]   {remote_path}")
            continue

        assert icloud is not None
        try:
            local_path = os.path.join(work_dir, item.id)
            print(f"[copy]   {remote_path}")
            gdrive.download(item, local_path)
            icloud.upload(local_path, remote_path)
            os.remove(local_path)
            manifest.mark(
                item.id,
                {"name": item.name, "path": remote_path, "md5": item.md5},
            )
            counts["files"] += 1
        except Exception as exc:  # noqa: BLE001 - keep going on per-file errors
            counts["errors"] += 1
            print(f"  ! failed: {exc}", file=sys.stderr)

    print(
        "\nDone. "
        f"{counts['files']} files copied, "
        f"{counts['folders']} folders, "
        f"{counts['skipped']} skipped (already done), "
        f"{counts['errors']} errors."
    )
    return 1 if counts["errors"] else 0


def main() -> None:
    sys.exit(run())


if __name__ == "__main__":
    main()

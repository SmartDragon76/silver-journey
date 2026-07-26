"""Find duplicate photos/files before (or after) migrating.

Two detection levels:

* **Exact** — byte-for-byte identical files, found via SHA-256. No false
  positives; catches the very common "same photo in Drive *and* Google Photos".
* **Near** — the same image resized or re-compressed so the bytes differ but it
  looks identical. Found via a perceptual hash (Pillow + imagehash). Optional:
  if those libraries aren't installed, only exact detection runs.

The tool is read-only by default: it *reports* duplicate groups. Pass an action
(``--action move`` or ``--action delete``) to actually reclaim space, keeping
one file from each group.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Iterable, Optional

# Perceptual hashing is optional; exact dedup works without it.
try:
    from PIL import Image
    import imagehash

    _PERCEPTUAL_AVAILABLE = True
except ImportError:  # pragma: no cover - depends on optional install
    _PERCEPTUAL_AVAILABLE = False

IMAGE_EXTS = {
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff", ".tif",
    ".webp", ".heic", ".heif",
}


@dataclass
class DuplicateGroup:
    """A set of files considered duplicates of one another."""

    kind: str  # "exact" or "near"
    key: str  # the shared hash
    paths: list[str] = field(default_factory=list)

    @property
    def wasted_bytes(self) -> int:
        """Bytes reclaimable by keeping one file and removing the rest."""
        sizes = sorted(_safe_size(p) for p in self.paths)
        return sum(sizes[:-1]) if len(sizes) > 1 else 0

    def keeper(self) -> str:
        """The file to keep: shortest path, then lexical order (stable)."""
        return sorted(self.paths, key=lambda p: (len(p), p))[0]


def iter_files(root: str, images_only: bool, skip_dir: Optional[str] = None) -> Iterable[str]:
    skip_abs = os.path.abspath(skip_dir) if skip_dir else None
    for dirpath, dirnames, filenames in os.walk(root):
        if skip_abs:
            # Prune the quarantine dir so moved duplicates aren't re-scanned.
            dirnames[:] = [
                d for d in dirnames
                if os.path.abspath(os.path.join(dirpath, d)) != skip_abs
            ]
        for name in filenames:
            path = os.path.join(dirpath, name)
            if not os.path.isfile(path):
                continue
            if images_only and os.path.splitext(name)[1].lower() not in IMAGE_EXTS:
                continue
            yield path


def sha256(path: str, chunk: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def find_exact(paths: list[str]) -> list[DuplicateGroup]:
    """Group files by identical content.

    Optimization: only hash files whose size collides with another file — a
    unique size can't have a duplicate, so we skip hashing it entirely.
    """
    by_size: dict[int, list[str]] = defaultdict(list)
    for p in paths:
        by_size[_safe_size(p)].append(p)

    by_hash: dict[str, list[str]] = defaultdict(list)
    for size, group in by_size.items():
        if len(group) < 2:
            continue
        for p in group:
            try:
                by_hash[sha256(p)].append(p)
            except OSError as exc:
                print(f"  ! could not read {p}: {exc}", file=sys.stderr)

    return [
        DuplicateGroup("exact", key, sorted(members))
        for key, members in by_hash.items()
        if len(members) > 1
    ]


def find_near(paths: list[str], threshold: int = 4) -> list[DuplicateGroup]:
    """Group visually-similar images via perceptual hash (Hamming distance).

    ``threshold`` is the max differing bits between two hashes to call them the
    same image; 0 means pixel-identical after normalization, ~4 tolerates
    re-compression. Requires Pillow + imagehash.
    """
    if not _PERCEPTUAL_AVAILABLE:
        raise RuntimeError(
            "Near-duplicate detection needs Pillow and imagehash: "
            "pip install Pillow imagehash"
        )

    hashes: list[tuple[str, "imagehash.ImageHash"]] = []
    for p in paths:
        if os.path.splitext(p)[1].lower() not in IMAGE_EXTS:
            continue
        try:
            with Image.open(p) as img:
                hashes.append((p, imagehash.phash(img)))
        except Exception as exc:  # noqa: BLE001 - unreadable/corrupt image
            print(f"  ! could not hash image {p}: {exc}", file=sys.stderr)

    # Union-find so A~B and B~C put A, B, C in one group even if A and C differ
    # by slightly more than the threshold.
    parent: dict[int, int] = {i: i for i in range(len(hashes))}

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        parent[find(i)] = find(j)

    for i in range(len(hashes)):
        for j in range(i + 1, len(hashes)):
            if hashes[i][1] - hashes[j][1] <= threshold:
                union(i, j)

    clusters: dict[int, list[str]] = defaultdict(list)
    for i, (path, _h) in enumerate(hashes):
        clusters[find(i)].append(path)

    return [
        DuplicateGroup("near", str(hashes[root][1]), sorted(members))
        for root, members in clusters.items()
        if len(members) > 1
    ]


def _safe_size(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _human(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024
    return f"{n:.1f} TB"


def apply_action(
    groups: list[DuplicateGroup],
    action: str,
    quarantine_dir: Optional[str],
    root: str,
) -> int:
    """Keep one file per group; move or delete the others. Returns files acted on.

    For ``move``, the quarantine mirrors each file's path *relative to the
    scanned root* so the original layout is recoverable.
    """
    acted = 0
    root = os.path.abspath(root)
    quarantine_abs = os.path.abspath(quarantine_dir) if quarantine_dir else None
    for g in groups:
        keeper = g.keeper()
        for path in g.paths:
            if path == keeper:
                continue
            try:
                if action == "delete":
                    os.remove(path)
                elif action == "move":
                    assert quarantine_abs
                    rel = os.path.relpath(os.path.abspath(path), root)
                    dest = os.path.join(quarantine_abs, rel)
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    shutil.move(path, dest)
                acted += 1
            except OSError as exc:
                print(f"  ! failed to {action} {path}: {exc}", file=sys.stderr)
    return acted


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="gdrive-to-icloud dedupe",
        description="Find (and optionally remove) duplicate photos/files.",
    )
    p.add_argument("directory", help="Folder to scan recursively.")
    p.add_argument(
        "--mode",
        choices=("exact", "near", "both"),
        default="exact",
        help="exact = identical bytes; near = visually similar images; both.",
    )
    p.add_argument(
        "--images-only",
        action="store_true",
        help="Only consider image files (recommended for photo libraries).",
    )
    p.add_argument(
        "--threshold",
        type=int,
        default=4,
        help="Near-duplicate sensitivity (max differing bits, default 4).",
    )
    p.add_argument(
        "--action",
        choices=("report", "move", "delete"),
        default="report",
        help="report (default, read-only), move to --quarantine, or delete.",
    )
    p.add_argument(
        "--quarantine",
        default="duplicates_quarantine",
        help="Where 'move' relocates duplicates (default: duplicates_quarantine).",
    )
    return p


def run(argv: Optional[list[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)
    if not os.path.isdir(args.directory):
        print(f"error: not a directory: {args.directory}", file=sys.stderr)
        return 2

    skip = args.quarantine if args.action == "move" else None
    paths = list(iter_files(args.directory, args.images_only, skip))
    print(f"Scanning {len(paths)} files under {args.directory} ...")

    groups: list[DuplicateGroup] = []
    if args.mode in ("exact", "both"):
        groups.extend(find_exact(paths))
    if args.mode in ("near", "both"):
        if not _PERCEPTUAL_AVAILABLE:
            print(
                "warning: Pillow/imagehash not installed; skipping near-duplicate scan.",
                file=sys.stderr,
            )
        else:
            near = find_near(paths, args.threshold)
            # Drop near-groups already fully covered by an exact group.
            exact_sets = [set(g.paths) for g in groups if g.kind == "exact"]
            groups.extend(
                g for g in near if not any(set(g.paths) <= s for s in exact_sets)
            )

    total_wasted = sum(g.wasted_bytes for g in groups)
    dup_files = sum(len(g.paths) - 1 for g in groups)

    for g in groups:
        print(f"\n[{g.kind}] {len(g.paths)} copies (~{_human(g.wasted_bytes)} reclaimable):")
        print(f"    keep:   {g.keeper()}")
        for path in g.paths:
            if path != g.keeper():
                print(f"    dup:    {path}")

    print(
        f"\n{len(groups)} duplicate group(s), {dup_files} redundant file(s), "
        f"~{_human(total_wasted)} reclaimable."
    )

    if args.action != "report" and groups:
        quarantine = args.quarantine if args.action == "move" else None
        acted = apply_action(groups, args.action, quarantine, args.directory)
        verb = "moved" if args.action == "move" else "deleted"
        print(f"{verb} {acted} duplicate file(s).")

    return 0


def main() -> None:
    sys.exit(run())


if __name__ == "__main__":
    main()

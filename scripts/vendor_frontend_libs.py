"""Vendor the frontend's third-party libraries for offline first load.

Stabilisation batch 8 (D-STAB8-2/D-STAB8-4): the app used to load marked,
DOMPurify, highlight.js, KaTeX and Mermaid from cdnjs/jsdelivr at runtime, so
an offline first load lost code highlighting, math, diagrams, and — most
seriously — the DOMPurify sanitizer. The exact same versions are now vendored
under ``mainfiles/frontend/js/vendor/`` and pinned by hash in
``scripts/vendor_manifest.json`` (the single source of truth).

Usage (run from the repo root):

    python scripts/vendor_frontend_libs.py --check
        Verify every vendored file against the manifest. No network.
        This is what the test suite runs (tests/test_stab8_vendor_libs.py).

    python scripts/vendor_frontend_libs.py --download
        Re-fetch every file from its pinned URL and refuse to write unless
        the bytes match the manifest hash. Use after a fresh clone to
        restore the vendored tree (including the binary KaTeX fonts, which
        the GitHub connector snapshot push cannot carry — see below).

    python scripts/vendor_frontend_libs.py --refresh
        Update procedure for a library version bump: edit the version + url
        in ``vendor_manifest.json`` first, then run --refresh. It downloads
        the new bytes, writes them into the vendor tree, updates the
        manifest hashes, and prints every new hash for review. Commit the
        manifest + files together; the test then pins the new hashes.

Binary-file note: the KaTeX fonts (``js/vendor/katex/fonts/*.woff2|*.woff|*.ttf``)
are binary and NOT pushable via the GitHub connector snapshot route (UTF-8
only), exactly like the e2e visual-baseline PNGs. A future snapshot push must
exclude them; restore them on the other side with ``--download``.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "scripts" / "vendor_manifest.json"
VENDOR_ROOT = ROOT / "mainfiles" / "frontend"


def load_manifest() -> dict:
    with MANIFEST.open(encoding="utf-8") as handle:
        return json.load(handle)


def sha256_file(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def check(manifest: dict) -> int:
    """Verify every vendored file against the manifest. No network."""
    failures = []
    for entry in manifest["files"]:
        path = VENDOR_ROOT / entry["path"]
        if not path.is_file():
            print(f"MISSING {entry['path']}")
            failures.append(entry["path"])
            continue
        got = sha256_file(path)
        if got != entry["sha256"]:
            print(f"HASH MISMATCH {entry['path']}: got {got} want {entry['sha256']}")
            failures.append(entry["path"])
        elif path.stat().st_size != entry.get("bytes", path.stat().st_size):
            print(f"SIZE MISMATCH {entry['path']}")
            failures.append(entry["path"])
    if failures:
        print(f"vendor check FAILED: {len(failures)} file(s) bad, "
              f"{len(manifest['files']) - len(failures)} ok")
        return 1
    print(f"vendor check OK: {len(manifest['files'])} files match the manifest")
    return 0


def _download(url: str) -> bytes:
    try:
        with urlopen(url, timeout=60) as response:
            return response.read()
    except (URLError, TimeoutError) as error:
        raise SystemExit(f"Could not download {url}: {error}") from error


def download(manifest: dict, *, refresh: bool) -> int:
    """Fetch from the pinned URLs. Without --refresh, bytes must match the
    manifest hash or nothing is written; with --refresh the manifest hashes
    are updated to the downloaded bytes (review them before committing)."""
    updated = []
    for entry in manifest["files"]:
        data = _download(entry["url"])
        got = hashlib.sha256(data).hexdigest()
        if refresh:
            if got != entry["sha256"]:
                print(f"REFRESH {entry['path']}: {entry['sha256'][:12]}… -> {got[:12]}… "
                      f"({len(data)} bytes)")
                entry["sha256"] = got
                entry["bytes"] = len(data)
                updated.append(entry["path"])
            else:
                print(f"UNCHANGED {entry['path']}")
        elif got != entry["sha256"]:
            print(f"HASH MISMATCH on download {entry['path']}: got {got} "
                  f"want {entry['sha256']} — not written")
            return 1
        path = VENDOR_ROOT / entry["path"]
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
            staged = Path(temporary.name)
        try:
            staged.write_bytes(data)
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)
    if refresh:
        with MANIFEST.open("w", encoding="utf-8") as handle:
            json.dump(manifest, handle, indent=2)
            handle.write("\n")
        print(f"refresh done: {len(updated)} hash(es) updated — "
              "review them and commit manifest + files together")
    else:
        print(f"download OK: {len(manifest['files'])} files match the manifest")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true",
                       help="Verify vendored files against the manifest (no network).")
    group.add_argument("--download", action="store_true",
                       help="Re-fetch pinned URLs; refuse unless hashes match.")
    group.add_argument("--refresh", action="store_true",
                       help="Download and update manifest hashes for a version bump.")
    args = parser.parse_args(argv)
    manifest = load_manifest()
    if args.check:
        return check(manifest)
    return download(manifest, refresh=args.refresh)


if __name__ == "__main__":
    sys.exit(main())

"""Run the two isolated Chromium suites required by the browser release check."""

import argparse
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = {
    "marked-15.0.7.min.js": (
        "https://cdnjs.cloudflare.com/ajax/libs/marked/15.0.7/marked.min.js",
        "934e3e36e9e2da0afb1a6e75075bb0f09af05293a844e84a7477ef40911c349a",
    ),
    "purify-3.2.4.min.js": (
        "https://cdnjs.cloudflare.com/ajax/libs/dompurify/3.2.4/purify.min.js",
        "8eb41b658831fab175fad9bcd00fcb2d84e0ed3a25a55053d4ecd4444b8b43a0",
    ),
    "highlight-11.11.0.min.js": (
        "https://cdnjs.cloudflare.com/ajax/libs/highlight.js/11.11.0/highlight.min.js",
        "5709f519cf5345ca5b2bfc464f7137d874a48d3fcf4f011e48f8adfba56c2068",
    ),
    "katex-0.16.9.min.js": (
        "https://cdn.jsdelivr.net/npm/katex@0.16.9/dist/katex.min.js",
        "dc84b296ec3e884de093158f760fd9d45b6c7abe58b5381557f4e138f46a58ae",
    ),
    "mermaid-10.6.1.min.js": (
        "https://cdn.jsdelivr.net/npm/mermaid@10.6.1/dist/mermaid.min.js",
        "9a6dd17b7cbbc65be1fb2083fa5fd9b3577e3d4d0011a77ddcc916be58df9bfb",
    ),
}


def verify_fixtures(directory: Path, *, download: bool) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for filename, (url, expected_hash) in FIXTURES.items():
        path = directory / filename
        if path.is_file():
            with path.open("rb") as fixture:
                if hashlib.file_digest(fixture, "sha256").hexdigest() == expected_hash:
                    continue
        # The production renderer bundles are the release fixtures. Check
        # their pinned hashes before using them, even on an offline runner.
        name = filename.split("-", 1)[0]
        vendor = ROOT / "mainfiles/frontend/js/vendor"
        bundle = (vendor / "katex" if name == "katex" else vendor) / f"{name}.min.js"
        if bundle.is_file():
            data = bundle.read_bytes()
            if hashlib.sha256(data).hexdigest() != expected_hash:
                raise SystemExit(f"Vendored browser fixture {filename} failed SHA-256 verification.")
            path.write_bytes(data)
            continue
        if not download:
            raise SystemExit(f"Missing or invalid browser fixture {filename}. Rerun with --download-fixtures.")
        try:
            with urlopen(url, timeout=45) as response:
                data = response.read(4 * 1024 * 1024 + 1)
        except (URLError, TimeoutError) as error:
            raise SystemExit(f"Could not download browser fixture {filename}: {error}") from error
        if hashlib.sha256(data).hexdigest() != expected_hash:
            raise SystemExit(f"Downloaded browser fixture {filename} failed SHA-256 verification.")
        with NamedTemporaryFile(dir=directory, delete=False) as temporary:
            staged = Path(temporary.name)
        try:
            staged.write_bytes(data)
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)


def run_suite(script: Path) -> int:
    print(f"Running {script.name}", flush=True)
    skipped = []
    frame = None
    location = re.compile(r'File ".*[/\\]' + re.escape(script.name) + r'", line (\d+), in (\w+)')
    with subprocess.Popen(
        [sys.executable, "-X", "utf8", "-u", str(script)],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    ) as process:
        for line in process.stdout:
            print(line.rstrip(), flush=True)
            if match := location.search(line):
                frame = match.groups()
            if line.startswith("SKIP:"):
                skipped.append(line.strip())
        status = process.wait()
    if status and os.getenv("GITHUB_ACTIONS"):
        number, function = frame or ("1", "startup")
        print(f"::error file=tests/e2e/{script.name},line={number}::"
              f"Browser release failed in {function} (exit {status})")
    if status:
        return status
    if skipped:
        print(f"Release check failed because {script.name} skipped {len(skipped)} check(s).", flush=True)
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download-fixtures", action="store_true", help="Fetch missing pinned renderer bundles.")
    args = parser.parse_args()
    verify_fixtures(ROOT / "test-results", download=args.download_fixtures)
    for name in ("verify_workspace_tabs.py", "verify_app_smoke.py"):
        status = run_suite(ROOT / "tests" / "e2e" / name)
        if status:
            return status
    print("Browser release checks passed.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

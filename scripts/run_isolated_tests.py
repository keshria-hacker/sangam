"""Run pytest from a copy of the working tree with isolated configuration and data."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory, gettempdir


ROOT = Path(__file__).resolve().parents[1]
SAFE_ENV = {"PATH", "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PATHEXT", "COMSPEC", "PROCESSOR_ARCHITECTURE"}
EMBEDDING_ARCHIVE = Path(".cache/chroma/onnx_models/all-MiniLM-L6-v2/onnx.tar.gz")
PYTEST_ENTRY = r"""
import ipaddress
from pathlib import Path
import re
import sys

def fixture_only(event, args):
    if event == "subprocess.Popen":
        executable, command = args[:2]
        if isinstance(command, (list, tuple)):
            command = command[0] if command else ""
        provider = r'(?i)(?:^|[\\/\s"])(?:ollama|lmstudio|lms)(?:\.exe)?(?=["\s]|$)'
        if Path(str(executable)).stem.casefold() in {"ollama", "lmstudio", "lms"} or re.search(provider, str(command)):
            raise PermissionError("Provider processes are disabled in the test fixture")
    if event == "socket.connect" and isinstance(args[1], tuple):
        host = args[1][0]
        if not ipaddress.ip_address(host).is_loopback:
            raise OSError("External connections are disabled in the test fixture")

sys.addaudithook(fixture_only)
import pytest
raise SystemExit(pytest.main(sys.argv[1:]))
"""


def git_paths(*args: str) -> list[str]:
    result = subprocess.check_output(["git", "ls-files", "-z", *args], cwd=ROOT)
    return [os.fsdecode(path) for path in result.split(b"\0") if path]


def copy_sources(snapshot: Path) -> None:
    paths = git_paths()
    # Untracked sources under the three trees are copied too, but only
    # for the extensions the suite can execute or index: Python, and
    # every extension the code graph extracts (.js/.jsx/.mjs/.cjs/
    # .ts/.tsx) — a .ts fixture left out here silently shrinks the
    # graph under test (SG-0262: web/types.ts was missing from the
    # snapshot, so the fixture indexed 12 files instead of 13).
    paths.extend(path for path in git_paths(
        "--others", "--exclude-standard", "--", "mainfiles/backend", "mainfiles/frontend/js", "tests",
    ) if Path(path).suffix in {
        ".py", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"})
    # Vendored frontend assets (stabilisation batch 8): the untracked-copy
    # allowlist above covers code only, so the vendor tree's CSS and binary
    # fonts plus the manifest in scripts/ would silently be missing from the
    # snapshot — tests/test_stab8_vendor_libs.py then fails on files that
    # exist in the working tree. The vendor tree is shipped product, not a
    # fixture: copy it whole (same SG-0262 reasoning as the .ts fix above).
    paths.extend(path for path in git_paths(
        "--others", "--exclude-standard", "--", "mainfiles/frontend/js/vendor",
    ))
    paths.extend(path for path in git_paths(
        "--others", "--exclude-standard", "--", "scripts/vendor_manifest.json",
    ))
    for path in dict.fromkeys(paths):
        relative = Path(path)
        source = ROOT / relative
        if source.is_symlink() or not source.is_file() or relative.name == ".env":
            continue
        destination = snapshot / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)


def test_environment(snapshot: Path, archive: Path | None) -> dict[str, str]:
    fixture_home = snapshot / "fixture-home"
    fixture_temp = snapshot / "fixture-temp"
    fixture_home.mkdir()
    fixture_temp.mkdir()
    if archive:
        destination = fixture_home / EMBEDDING_ARCHIVE
        destination.parent.mkdir(parents=True)
        shutil.copyfile(archive, destination)
    env = {key: value for key, value in os.environ.items() if key.upper() in SAFE_ENV}
    env.update(
        HOME=str(fixture_home), USERPROFILE=str(fixture_home), APPDATA=str(fixture_home),
        LOCALAPPDATA=str(fixture_home), TMP=str(fixture_temp), TEMP=str(fixture_temp), TMPDIR=str(fixture_temp),
        PYTHONUTF8="1", PYTHONUNBUFFERED="1", OLLAMA_BASE_URL="http://127.0.0.1:1", OLLAMA_AUTO_START="false",
        DATABASE_URL=f"sqlite+aiosqlite:///{(snapshot / 'standalone.db').as_posix()}",
    )
    return env


def run_suite(snapshot: Path, env: dict[str, str], log: Path, arguments: list[str], timeout: int) -> int:
    print(f"Running isolated suite. Log at {log}", flush=True)
    with log.open("w", encoding="utf-8") as stream:
        process = subprocess.Popen(
            [sys.executable, "-u", "-c", PYTEST_ENTRY, *arguments],
            cwd=snapshot, env=env, stdout=stream, stderr=subprocess.STDOUT,
        )
        try:
            return process.wait(timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as error:
            if os.name == "nt" and process.poll() is None:
                try:
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                                   capture_output=True, check=False, timeout=5)
                except (OSError, subprocess.TimeoutExpired):
                    pass
            try:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=10)
            except (OSError, subprocess.TimeoutExpired) as stop_error:
                print(f"Could not stop the isolated test process ({type(stop_error).__name__}).", file=sys.stderr)
            if isinstance(error, KeyboardInterrupt):
                return 130
            print(f"Test run exceeded {timeout} seconds. See {log}.", file=sys.stderr)
            return 124


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", default=datetime.now(UTC).strftime("%Y%m%d-%H%M%S"))
    parser.add_argument("--cached-embeddings", action="store_true", help="Copy the existing local MiniLM archive.")
    parser.add_argument("--timeout", type=int, help="Maximum run time in seconds.")
    parser.add_argument("--scratch-dir", type=Path, help="Parent directory for the temporary test snapshot.")
    parser.add_argument("pytest_args", nargs=argparse.REMAINDER, help="Pytest options and paths after --.")
    options = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", options.tag):
        parser.error("Use letters, digits, hyphens or underscores for --tag.")
    if options.timeout is not None and options.timeout < 1:
        parser.error("--timeout must be a positive number.")
    archive = Path.home() / EMBEDDING_ARCHIVE if options.cached_embeddings else None
    if archive and not archive.is_file():
        parser.error(f"The local MiniLM archive was unavailable at {archive}.")
    arguments = options.pytest_args
    if arguments[:1] == ["--"]:
        arguments = arguments[1:]
    timeout = options.timeout or (540 if arguments else 2700)
    results = ROOT / "test-results"
    results.mkdir(exist_ok=True)
    log = results / f"isolated-pytest-{options.tag}.log"
    scratch = options.scratch_dir
    if scratch is None and any(brace in gettempdir() for brace in "{}"):
        # Loguru interprets braces in its sink paths as formatting fields.
        scratch = results / "scratch"
    if scratch is not None:
        scratch = scratch.resolve()
        if any(brace in str(scratch) for brace in "{}"):
            parser.error("--scratch-dir must resolve to a path without braces.")
        scratch.mkdir(parents=True, exist_ok=True)
    # Native storage keeps WSL pytest capture off the Windows mount by default.
    with TemporaryDirectory(prefix="sangam-suite-", dir=scratch, ignore_cleanup_errors=True) as temp:
        snapshot = Path(temp)
        copy_sources(snapshot)
        env = test_environment(snapshot, archive)
        result = run_suite(snapshot, env, log, arguments or ["-vv", "--tb=short"], timeout)
    if snapshot.exists():
        print(f"Temporary test files remain locked at {snapshot}.", file=sys.stderr)
    print(f"Isolated suite exit code {result}", flush=True)
    return result


if __name__ == "__main__":
    raise SystemExit(main())

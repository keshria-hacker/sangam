"""P4-G8: test backends must never write fixture data into the real
Chroma store. `TEST_MODE=1` without CHROMA_DB_PATH defaults to a
temp-dir store; the production default is unchanged; an explicit
CHROMA_DB_PATH always wins. (38 bench/e2e fixture records were cleaned
out of mainfiles/.chromadb on 2026-12-11; none was real user data.)
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAINFILES = ROOT / "mainfiles"


def _chroma_dir(extra_env):
    env = {k: v for k, v in os.environ.items()
           if k not in ("CHROMA_DB_PATH", "TEST_MODE")}
    env.update(extra_env)
    result = subprocess.run(
        [sys.executable, "-c",
         "from backend.rag import CHROMA_DB_DIR; print(CHROMA_DB_DIR)"],
        cwd=MAINFILES, env=env, capture_output=True, text=True, timeout=60, check=False,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    return result.stdout.strip().splitlines()[-1]


def test_test_mode_defaults_to_temp_store():
    assert _chroma_dir({"TEST_MODE": "1"}) == str(
        Path(tempfile.gettempdir()) / "sangam-test-chromadb")


def test_production_default_unchanged():
    assert _chroma_dir({}) == str(MAINFILES / ".chromadb")


def test_explicit_path_wins_over_test_mode(tmp_path):
    target = tmp_path / "chroma"
    assert _chroma_dir(
        {"TEST_MODE": "1", "CHROMA_DB_PATH": str(target)}) == str(target)

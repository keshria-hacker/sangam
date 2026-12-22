"""P6-D performance margins: measured startup/RSS wins stay pinned.

1. Launcher (``start.py``): the pandas import exists only to surface a
   Windows AppLocker block with a friendly message. It ran on every OS,
   costing ~1.0 s and ~57 MB RSS in a process that stays resident for
   the whole session. It is now guarded to ``os.name == "nt"``; Windows
   behaviour is unchanged.
2. ``backend.context_manager``: tiktoken was a top-level import taxed on
   every backend start (~0.05 s) although only
   ``_get_encoding_for_model`` uses it. It is now function-local (the
   P4-G7 pattern); the first chat turn pays, startup does not.
"""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAINFILES = ROOT / "mainfiles"


def test_launcher_pandas_check_is_windows_only():
    source = (ROOT / "start.py").read_text(encoding="utf-8")
    assert 'if os.name == "nt":\n        import pandas' in source
    # No unguarded top-level pandas import remains.
    assert "\nimport pandas" not in source


def test_launcher_import_does_not_load_pandas_off_windows():
    if os.name == "nt":
        return  # the AppLocker check is deliberate there
    code = (
        "import importlib.util, sys; "
        "spec = importlib.util.spec_from_file_location('start_launcher', 'start.py'); "
        "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); "
        "print('pandas' in sys.modules)"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.strip().endswith("False"), result.stdout


def test_context_manager_has_no_top_level_tiktoken_import():
    source = (MAINFILES / "backend/context_manager.py").read_text(encoding="utf-8")
    assert "\nimport tiktoken\n" not in source
    # The lazy import still exists at its single use site.
    assert "    import tiktoken" in source


def test_backend_main_import_does_not_load_tiktoken(tmp_path):
    env = dict(
        os.environ,
        DATABASE_URL=f"sqlite+aiosqlite:///{tmp_path}/p6d.db",
        TEST_MODE="1",
    )
    code = (
        "import sys; import backend.main; "
        "print('tiktoken' in sys.modules)"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=MAINFILES,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.strip().endswith("False"), result.stdout


def test_token_counting_still_works_after_lazy_import():
    from backend.context_manager import _get_encoding_for_model, count_tokens

    encoding = _get_encoding_for_model("gpt-4o")
    assert count_tokens("hello world", encoding) > 0
    assert count_tokens("", encoding) == 0

"""P4-G7 cold start: heavy single-use libraries stay off the import path.

Profile (2026-12-11): `import backend.main` was breadth-bound (89 route
modules), with three single-function libraries taxed on every start —
tenacity (~0.12 s, skill retry loop), PIL (~0.10 s, OpenRouter image
decode), numpy (~0.07 s, voice VAD). They are now function-local imports;
first use pays, startup does not. Behaviour is unchanged and covered by
the existing voice/executor/image tests.
"""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAINFILES = ROOT / "mainfiles"


def test_no_top_level_heavy_imports():
    openrouter = (MAINFILES / "backend/image_gen/openrouter.py").read_text(encoding="utf-8")
    executor = (MAINFILES / "backend/skills/executor.py").read_text(encoding="utf-8")
    vad = (MAINFILES / "backend/voice/vad.py").read_text(encoding="utf-8")
    assert "\nfrom PIL import" not in openrouter
    assert "\nfrom tenacity import" not in executor
    assert "\nimport numpy" not in vad
    # The lazy imports still exist at their single use sites.
    assert "    from PIL import Image" in openrouter
    assert "from tenacity import (" in executor
    assert vad.count("    import numpy as np") == 3  # 2 runtime lazy + 1 TYPE_CHECKING (P5-C)


def test_backend_main_import_does_not_load_heavy_libraries(tmp_path):
    env = dict(
        os.environ,
        DATABASE_URL=f"sqlite+aiosqlite:///{tmp_path}/cold.db",
        TEST_MODE="1",
    )
    code = (
        "import sys; import backend.main; "
        "print([m for m in ('PIL', 'tenacity', 'numpy') if m in sys.modules])"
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
    assert result.stdout.strip().endswith("[]"), result.stdout

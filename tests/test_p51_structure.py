"""Phase 51 agent F: the repository structure stays clean and honest.

Pins the defects found in the deep structure audit
(docs/planning/phase51/P51-F.md):

* .gitignore scratch patterns are anchored to the repo root, so they
  cannot silently hide a real same-named file elsewhere
  (the bare ``test_tools.py`` pattern also ignored ``tests/test_tools.py``),
  and the frontend scratch patterns point at ``mainfiles/frontend/``
  (the pre-move ``frontend/`` paths matched nothing real).
* .dockerignore excludes nested runtime data (``**/uploads/`` etc. —
  a bare name matches only at the context root in Docker, so
  ``mainfiles/uploads`` and ``mainfiles/history`` used to enter the
  build context) and never excludes a path either Dockerfile COPYs.
* Every script in ``scripts/`` is indexed in ``scripts/README.md``;
  the three proven-dead one-off scripts stay gone.
* The README layout names only paths that exist, and the header image
  is the small WebP, not the 1.6 MB PNG.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]


def _patterns(name: str) -> list[str]:
    lines = (_ROOT / name).read_text(encoding="utf-8").splitlines()
    return [ln.strip() for ln in lines if ln.strip() and not ln.startswith("#")]


def test_gitignore_scratch_patterns_are_root_anchored():
    patterns = _patterns(".gitignore")
    for scratch in (
        "test_e2e_frontend.py",
        "run_backend_test.py",
        "reset_db.py",
        "test_tools.py",
        "fix*.py",
        "stream_events_impl.py",
        "start_debug.py",
    ):
        assert scratch not in patterns, f"bare {scratch} hides files at any depth"
        assert f"/{scratch}" in patterns
    assert "frontend/js/test_*.js" not in patterns  # stale pre-mainfiles path
    assert "mainfiles/frontend/js/test_*.js" in patterns
    assert "mainfiles/frontend/test_*.html" in patterns
    assert "/sangam-*.zip" in patterns  # release ZIPs are not source
    assert ".venv-linux/" in patterns or ".venv-*/" in patterns


def test_dockerignore_excludes_nested_user_data():
    patterns = _patterns(".dockerignore")
    for nested in ("**/uploads/", "**/history/", "**/logs/", "**/.chromadb/",
                   "**/__pycache__/", "**/*.db"):
        assert nested in patterns, f"{nested} missing: nested data leaks into context"
    assert "mainfiles/config/*" in patterns
    assert "!mainfiles/config/skills/" in patterns
    assert "!mainfiles/config/skills/**" in patterns
    assert patterns.index("!mainfiles/config/skills/**") > patterns.index("*.md")
    skills_include = patterns.index("!mainfiles/config/skills/**")
    assert patterns.index("mainfiles/config/skills/.pack_state.json",
                          skills_include + 1) > skills_include
    assert "!mainfiles/backend/skills/**/SKILL.md" in patterns
    assert "!mainfiles/backend/teams/personas/**/*.md" in patterns
    assert patterns.index("!mainfiles/backend/skills/**/SKILL.md") > patterns.index(
        "*.md"
    )
    assert patterns.index("!mainfiles/backend/teams/personas/**/*.md") > patterns.index(
        "*.md"
    )
    assert "mainfiles/backend/skills/**/references/**/*.md" in patterns
    assert "mainfiles/backend/skills/**/templates/**/*.md" in patterns
    for excluded in ("tests/", "docs/", "desktop/", "scripts/",
                     "integration-program/"):
        assert excluded in patterns


def test_dockerignore_never_excludes_dockerfile_copy_inputs():
    patterns = set(_patterns(".dockerignore"))
    copy_inputs = [
        "requirements.txt",
        "start.py",
        "supervisord.conf",
        "mainfiles/backend/",
        "mainfiles/config/skills/",
        "mainfiles/frontend/",
    ]
    for path in copy_inputs:
        assert path not in patterns
        assert path.rstrip("/") not in patterns
        # No parent directory of a COPY input may be excluded either.
        parts = path.rstrip("/").split("/")
        for i in range(1, len(parts)):
            assert "/".join(parts[:i]) + "/" not in patterns
    # The Dockerfiles really do COPY exactly these (keeps the list honest).
    for dockerfile in ("Dockerfile", "Dockerfile.all"):
        text = (_ROOT / dockerfile).read_text(encoding="utf-8")
        for src in re.findall(r"^COPY\s+(?!-)(?:--from=\S+\s+)?(\S+)", text, re.M):
            if src.startswith("/"):
                continue  # builder-stage copy, not from the context
            assert (_ROOT / src).exists(), f"{dockerfile} COPYs missing {src}"


def test_every_script_is_indexed_and_dead_ones_stay_gone():
    index = (_ROOT / "scripts" / "README.md").read_text(encoding="utf-8")
    for entry in sorted((_ROOT / "scripts").iterdir()):
        if entry.is_file() and entry.name != "README.md":
            assert entry.name in index, f"scripts/{entry.name} not in scripts/README.md"
    for dead in ("merge_tests.py", "runtime_verify.py", "ui_verify_chrome.py"):
        assert not (_ROOT / "scripts" / dead).exists(), f"dead script {dead} returned"


def test_readme_layout_paths_exist_and_header_is_small():
    readme = (_ROOT / "README.md").read_text(encoding="utf-8")
    assert "docs/header.webp" in readme
    assert "docs/header.png" not in readme
    header = _ROOT / "docs" / "header.webp"
    assert header.exists() and header.stat().st_size < 200_000
    assert not (_ROOT / "docs" / "header.png").exists()
    layout = readme.split("Repository layout:", 1)[1].split("```text", 1)[1].split("```", 1)[0]
    for token in re.findall(r"^(\S+)", layout, re.M):
        candidate = token.rstrip("/")
        if "*" in candidate or candidate == "Dockerfile":
            continue
        if candidate.endswith("/.ts"):  # mainfiles/sangam_client.py/.ts pair
            candidate = candidate[: -len("/.ts")]
        assert (_ROOT / candidate).exists(), f"README layout names missing {token}"

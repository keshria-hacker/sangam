"""
Project-wide pytest bootstrap.

Puts the project root and `<root>/mainfiles` on `sys.path` so every test tree
can use the canonical import style:

    from backend.api import router      # <root>/mainfiles/backend/...

Loaded by pytest before any test module is imported, so the path setup applies
to `tests/` and `mainfiles/backend/tests/` alike.

QA-01/QA-06 (Phase 23, Windows laptop QA): the early-env block below MUST
stay before any `backend` import in this process. `backend.config.settings`
snapshots `DATABASE_URL` once at import and its default is the LIVE
database (`mainfiles/history/sangam.db`); a test module's module-level
`backend` import therefore bound the live DB, and a direct `pytest` run
(not the isolated runner, which pre-sets the env) destroyed schema/data
there. The same class applied to the feature-flag overrides file next to
the code, the Chroma store, and provider keys leaking in from the repo
`.env` that settings also reads. `tests/conftest.py` carries the identical
block (it is the first conftest loaded when pytest is invoked from inside
`tests/`); `tests/test_p23_qa_windows.py` pins both copies and the guard.
"""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# --- QA-01/QA-06 early test-state isolation (before any backend import) ---
# In-memory DB, forced: a live DATABASE_URL inherited from the shell or the
# repo .env must never reach the settings snapshot. Tests that need a
# file-backed DB monkeypatch `settings.DATABASE_URL` to a tmp_path file.
os.environ["DATABASE_URL"] = "sqlite+aiosqlite://"
os.environ["APP_DEBUG"] = "false"
# State files/dirs that default to live locations next to the code are
# redirected to a per-session temp dir via their existing env overrides.
# setdefault: the first conftest loaded wins (root vs tests/), and an
# operator-supplied path is honoured — unless it points inside mainfiles/,
# which the session guard below refuses.
_QA_STATE_DIR = Path(tempfile.mkdtemp(prefix="sangam-test-state-"))
for _qa_var, _qa_name in (
    ("SANGAM_FEATURE_FLAGS_PATH", "feature_flags.json"),  # QA-06
    ("CHROMA_DB_PATH", "chromadb"),
    ("SANGAM_HOOK_QUEUE_PATH", "hook_queue.json"),
    ("SANGAM_PHONE_APPROVAL_PATH", "phone_approval_tokens.json"),
    ("SANGAM_MEMORY_NOTES_DIR", "memory-notes"),
    ("SANGAM_LEARNINGS_DIR", "learnings"),
    ("SANGAM_ARTIFACT_REPRODUCE_STORE", "artifact_reproduce.json"),
    ("SANGAM_ARTIFACT_RENDER_CHECK_STORE", "artifact_render_check.json"),
):
    os.environ.setdefault(_qa_var, str(_QA_STATE_DIR / _qa_name))
del _qa_var, _qa_name
# Provider/connection secrets: settings reads the repo .env, so a direct
# pytest run on a real install would snapshot live keys (and a live Redis
# URL / MCP server list) into the test process. Blank them; tests that
# need a key set a fake one explicitly.
for _qa_secret in (
    "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "NVIDIA_NIM_API_KEY",
    "NVIDIA_API_KEY", "TOGETHER_API_KEY", "GROQ_API_KEY",
    "OPENROUTER_API_KEY", "DEEPSEEK_API_KEY", "MISTRAL_API_KEY",
    "GEMINI_API_KEY", "HF_TOKEN", "GATEWAY_API_KEY",
    "AZURE_OPENAI_API_KEY", "VOICE_OPENAI_API_KEY",
    "IMAGE_OPENAI_API_KEY", "VIDEO_GEN_API_KEY", "MUSIC_GEN_API_KEY",
    "JUPYTER_TOKEN", "WEB_SEARCH_API_KEY", "GITHUB_TOKEN",
    "REDIS_URL", "MCP_SERVERS_JSON",
):
    os.environ[_qa_secret] = ""
del _qa_secret
# MASTER_KEY sibling (P4-B1): settings snapshots it at import too.
if not os.environ.get("MASTER_KEY"):
    from cryptography.fernet import Fernet as _QA_Fernet

    os.environ["MASTER_KEY"] = _QA_Fernet.generate_key().decode()
    del _QA_Fernet


def _qa_assert_isolated(database_url, overrides_path, chroma_path, mainfiles_dir):
    """Refuse to run if test state still points at live locations.

    Pure check over explicit values so the probe test can prove the guard
    fires on a sentinel live path without ever touching a real database.
    """
    mainfiles = Path(mainfiles_dir).resolve()
    url = str(database_url).replace("\\", "/").lower()
    if "mainfiles/history" in url or url.rstrip("/").endswith("history/sangam.db"):
        raise RuntimeError(
            "QA-01 guard: DATABASE_URL points at the live database "
            f"({database_url!r}); refusing to run tests against it. "
            "The conftest early-env block must set an in-memory "
            "DATABASE_URL before any backend import."
        )
    for label, candidate in (
        ("feature-flag overrides", overrides_path),
        ("Chroma store", chroma_path),
    ):
        if candidate is None:
            continue
        resolved = Path(candidate).resolve()
        if resolved == mainfiles or mainfiles in resolved.parents:
            raise RuntimeError(
                f"QA-06 guard: {label} path {candidate!r} is inside "
                "mainfiles/ (live state); refusing to run tests "
                "against it."
            )


def pytest_sessionstart(session):
    """Session guard: fail the whole run before collection if the settings
    snapshot or state paths still bind live locations (e.g. backend was
    imported by a plugin before conftest, or an operator env override
    points into mainfiles/)."""
    for _path in (str(ROOT), str(ROOT / "mainfiles")):
        if _path not in sys.path:
            sys.path.insert(0, _path)
    from backend import database as _db  # noqa: PLC0415
    from backend import feature_flags as _ff  # noqa: PLC0415
    from backend.config import settings as _settings  # noqa: PLC0415

    _qa_assert_isolated(
        _settings.DATABASE_URL,
        _ff.OVERRIDES_PATH,
        os.environ.get("CHROMA_DB_PATH"),
        ROOT / "mainfiles",
    )
    engine = _db._engine  # guard must see an already-bound engine
    if engine is not None:
        _qa_assert_isolated(
            str(engine.url), None, None, ROOT / "mainfiles",
        )


for _path in (str(ROOT), str(ROOT / "mainfiles")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

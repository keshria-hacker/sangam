"""P51B121-A — stored/polled job and tool-call errors plain.

Probed at base 4faeaf439: media-job, deep-research and crawl
failures stored ``str(exc)[:500]`` verbatim (errno, private
paths, database jargon, empty string), MCP/delegated/background/
council/debate/compare/analysis failures did the same or only
secret-scrubbed, and the local service driver returned the raw
OSError with the private path. The person read those on poll,
in Runs, or in a notification. One helper now: an authored
plain sentence passes, anything else becomes the surface's
plain fallback naming what was kept and the next step.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_FALLBACK = ("That job could not finish. Your work was kept — "
             "try again in a moment.")
_JARGON = ("SECRETXYZ", "psycopg", "/home/", ".env", "Errno",
           "sqlite", "Traceback", "token=")


def _plain(message):
    assert message and message.endswith("."), message
    for word in _JARGON:
        assert word not in message, (word, message)
    return message


def test_raw_shapes_become_fallback():
    from backend.contracts import plain_failure_message

    raw = [
        FileNotFoundError(2, "No such file", "/home/user/private/notes.db"),
        RuntimeError("psycopg2 SECRETXYZ /home/x/.env exploded"),
        RuntimeError(""),
        RuntimeError("Audio media not found"),
        RuntimeError("Unknown persona: SECRETXYZ"),
        RuntimeError("sqlite3.OperationalError: no such table: jobs."),
        RuntimeError("cannot identify image file <_io.BytesIO object>."),
        "x" * 900,
        None,
    ]
    for value in raw:
        assert plain_failure_message(value, _FALLBACK) == _FALLBACK


def test_authored_plain_sentence_passes():
    from backend.contracts import plain_failure_message

    authored = ("That picture could not be read. Choose it again, "
                "then try once more. Nothing was made.")
    assert plain_failure_message(RuntimeError(authored), _FALLBACK) == authored
    assert _plain(plain_failure_message(
        "  That   file is too large.  Record a shorter one. ",
        _FALLBACK)) == "That file is too large. Record a shorter one."


def test_driver_start_error_plain_no_path():
    from backend.agent_runtime.drivers import LocalCommandDriver

    result = LocalCommandDriver().start(["/home/user/private/SECRETXYZ-tool"])
    assert result["ok"] is False
    assert _plain(result["error"]) == (
        "That service could not be started. Check it is installed, "
        "then try again.")


def test_surfaces_use_plain_helper():
    """No named surface stores/shows raw str(exc) any more."""
    sources = {
        "mainfiles/backend/api_routes/media_jobs_routes.py":
            "failure_error = plain_failure_message",
        "mainfiles/backend/research/deep_research.py":
            "job.error = plain_failure_message",
        "mainfiles/backend/api_routes/knowledge_routes.py":
            "plain_error = plain_failure_message",
        "mainfiles/backend/agent_mcp.py": "plain_failure_message(",
        "mainfiles/backend/api_routes/agent_mcp_routes.py":
            "plain_failure_message(",
        "mainfiles/backend/api_routes/conn2_routes.py":
            "plain_failure_message(",
        "mainfiles/backend/api_routes/agents_routes.py":
            "plain_failure_message(",
        "mainfiles/backend/chat_remainder.py": "plain_failure_message(",
        "mainfiles/backend/api_routes/deep_routes.py":
            "plain_failure_message(",
        "mainfiles/backend/api_routes/compare_routes.py":
            "plain_failure_message(",
        "mainfiles/backend/api_routes/data_analysis_routes.py":
            "plain_failure_message(",
    }
    for rel, needle in sources.items():
        text = (_ROOT / rel).read_text(encoding="utf-8")
        assert needle in text, rel
    knowledge = (_ROOT / "mainfiles/backend/api_routes/"
                 "knowledge_routes.py").read_text(encoding="utf-8")
    assert "Crawl failed:" not in knowledge
    assert "relations query failed" not in knowledge
    conn2 = (_ROOT / "mainfiles/backend/api_routes/"
             "conn2_routes.py").read_text(encoding="utf-8")
    assert "MCP call failed" not in conn2


def test_plain_looking_job_failure_hides_windows_file_path():
    from backend.contracts import plain_failure_message

    error = RuntimeError(r"Could not open C:\Users\SECRETXYZ\notes.txt.")
    assert plain_failure_message(error, _FALLBACK) == _FALLBACK

"""Round R lane A: chat / code / model setup / voice journeys.

Reproduced in real Chromium (desktop 1280 + phone 390, fresh
account, mock provider, local route fixtures only — no external
provider or fake-key test):

- Settings > Keys extra-key rows showed internal shorthand raw:
  "Stopped: auth_invalid", "Stopped: credits_exhausted",
  "disabled · paused for: gemini::gemini-2.5-pro (access_denied)".
  Now plain words (rejected key / no credits / switched off /
  cannot use it), unknown reasons stay generic, never raw.
- Connection check on a fresh setup showed nine Warnings, most
  for optional extras (four voice engines, tool servers) plus a
  duplicate providers row repeating the keys row, titles like
  "Sangam check: voice: kokoro", and "(s)" plurals / "registry" /
  "pack roots" / workspace path in details. Optional extras are
  now labelled Optional, the duplicate row is gone, titles and
  details are plain. Real warnings (no model, no key, Ollama not
  running) stay warnings.
- Automatic choice presets called a model that matches none of
  the needs the recommendation ("Vision: X — matches 0 of 1",
  "Learning: matches 0 of 0", "Multimodal"). Now: no connected
  model can do it yet + closest + what is missing, in plain
  words; Learning says what it is picked for.
- Code page: Run silently saved unsaved edits first (now says
  so), a large file opened in part said "opened truncated", and
  "Debt ledger" / "upgrade trigger" spoke developer shorthand.
  Now plain words throughout.

Verified good in the same sweep (no change): chat send/edit-
branch/quote-keeps-draft/failed-send-keeps-message+Retry, code
block Copy/Run, write-code save/run/error/outside-workspace
refusal, model picker search/no-results, key rows free-first
with saved-not-tested labels, local-model Serve failures plain,
mic dictation keeps the draft and says when it heard nothing,
Speak failure plain, phone 390 send/no overflow.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet as _Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", _Fernet.generate_key().decode())

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _read(rel: str) -> str:
    return (_ROOT / rel).read_text(encoding="utf-8")


SECTIONS = "mainfiles/frontend/js/features/settings/sections.js"
HOME = "mainfiles/frontend/js/features/home/home.js"
ROUTES = "mainfiles/frontend/js/features/routing/routes.js"
CODE = "mainfiles/frontend/js/features/code-agent/code-agent.js"


def test_extra_key_rows_speak_plain_words():
    src = _read(SECTIONS)
    # Every stored state/reason has a plain sentence; the raw
    # fallback (`|| entry.state`) that leaked "disabled" is gone.
    assert "disabled:'Switched off'" in src
    assert "|| entry.state" not in src
    assert "auth_invalid: 'the provider rejected this key'" in src
    assert "credits_exhausted: 'no credits left on this key'" in src
    assert "access_denied: 'this key cannot use it'" in src
    assert "model_not_found: 'the provider no longer offers it'" in src
    # Model shown without the provider:: prefix; unknown reasons
    # generic, never the raw slug.
    assert "String(l.model_id || '').split('::').pop()" in src
    assert "(${l.reason})" not in src
    assert "entry.terminal_reason ||" not in src
    # Pool shorthand gone from what the person reads.
    for jargon in ("Key pool", "Pool key removed", "added to the pool",
                   "Key re-enabled", "Other keys keep serving"):
        assert jargon not in src, jargon
    assert "not tested yet" in src  # saved is still not tested


def test_doctor_optional_extras_are_not_warnings():
    from backend.doctor import _engine_checks, _local_checks

    local = {c["name"]: c for c in _local_checks()}
    # Tool servers are optional: empty is a fine setup.
    assert local["mcp_servers"]["status"] == "info"
    assert "That is fine" in local["mcp_servers"]["detail"]
    # Plain details: no "(s)", registry, pack roots, raw path.
    blob = " ".join(c["detail"] for c in local.values())
    for jargon in ("(s)", "registry", "pack root", "Workspace root",
                   "configured"):
        assert jargon not in blob, jargon
    checks, matrix = _engine_checks()
    voice = [c for c in checks if c["name"].startswith("voice:")]
    assert voice and matrix
    for check in voice:
        # Extra voice engines are alternatives (browser voice may
        # already work), never warnings; the fix stays available.
        assert check["status"] in ("ok", "info"), check
        if check["status"] == "info":
            assert check.get("fix_hint"), check
    tools = next(c for c in checks if c["name"] == "tools")
    assert "(s)" not in tools["detail"]
    assert "registry" not in tools["detail"]


def test_doctor_db_checks_plain_and_no_duplicate_wording():
    from backend.doctor import _db_checks

    checks = asyncio.run(_db_checks(None))
    blob = " ".join(
        f"{c['detail']} {c.get('fix_hint') or ''}" for c in checks)
    assert "(s)" not in blob
    assert "configured" not in blob
    src = _read("mainfiles/backend/doctor.py")
    assert "No provider key saved yet." in src
    assert "switched on" in src  # automations, plain plural


def test_connection_check_titles_plain_and_deduped():
    src = _read(HOME)
    assert "Sangam check:" not in src.replace(
        'no "Sangam check:" prefix', "")
    for title in ("Provider keys", "Your workspace folder", "Skills",
                  "Tool servers (MCP)",
                  "Speaking voice (on this computer)",
                  "Listening voice (on this computer)",
                  "Online speech service", "Local speech engine"):
        assert title in src, title
    # Optional pill, not a warning in disguise.
    assert "status === 'info' ? 'Optional'" in src
    assert "'Not checked'" not in src
    # Providers row hidden when the keys row already says it.
    assert "other.name === 'keys'" in src


def test_presets_never_recommend_a_model_that_cannot_do_it():
    src = _read(ROUTES)
    assert "matches ${decision.capability_matches} of" not in src
    assert "no connected model can" in src
    assert "Closest is" in src
    assert "can do everything this task needs" in src
    # Learning has no needs: no "0 of 0".
    assert "picked for long study material" in src
    # Plain need words and task names.
    for words in ("see pictures", "hear sound", "cite sources",
                  "Pictures and sound", "Seeing pictures"):
        assert words in src, words
    assert "One recommended model per task" not in src


def test_code_page_run_says_it_saved_and_words_are_plain():
    src = _read(CODE)
    # Run saves first; the person is told, before and after.
    assert "Saved your changes. Running…" in src
    assert "Your changes were saved first." in src
    # Large-file guard in plain words.
    assert "only the first part of this large file is" in src
    assert "opened truncated" not in src
    # Shortcut notes, not a debt ledger with upgrade triggers.
    assert "Shortcut notes in your code" in src
    assert "Load shortcut notes" in src
    for jargon in ("Debt ledger", "Load debt ledger",
                   "no upgrade trigger", "harvested here"):
        assert jargon not in src, jargon

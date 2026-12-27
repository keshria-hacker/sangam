"""RAG-B: beginner paste shapes, round 2 (invisible + chat wrapping).

Reproduced before the fix (backend probes):
- A key copied from a PDF/web page can carry invisible
  characters (zero-width space, BOM, soft hyphen) inside it.
  They were saved verbatim, so the connection check failed and
  the beginner was told the key was wrong. Same for a gateway
  address (refused as "not an address", or saved with the
  invisible character inside the host) and a folder path
  ("could not find that folder" for a folder that exists).
- A key copied from API docs as a header line
  (``x-api-key: …`` / ``api-key: …``), from a chat message in
  markdown bold (``**…**``), from a placeholder the beginner
  filled in (``<…>``), or from Windows setup instructions
  (``setx NAME "…"``, ``$env:NAME="…"``) was saved with the
  wrapping still on.
- A gateway address copied as a markdown link, in bold/angle
  brackets, or as an ``OPENAI_BASE_URL=…`` / ``base_url: …``
  line was refused or saved wrong.

Invariants: cleaning never widens access — folder refusals
(whole computer, unknown %VAR%) still run on the cleaned
path; a markdown link to a non-http(s) scheme is still
refused plainly; wrapping alone still cleans to blank;
a folder name's ZWJ (emoji/script names) is never stripped;
ordinary keys/paths containing '=' padding stay whole.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.folder_grants import (  # noqa: E402
    FolderGrantError,
    clean_folder_path_input,
    validate_grant_path,
)
from backend.gateway_config import clean_gateway_endpoint  # noqa: E402
from backend.provider_keys import clean_pasted_api_key  # noqa: E402

KEY = "sk-ragb1234567890XYZ"
ADDR = "http://localhost:8080/v1"


def test_key_invisible_characters_are_removed():
    pastes = [
        "sk-\u200bragb1234567890XYZ",       # zero-width space
        "\ufeff" + KEY,                      # BOM from a file copy
        "sk-ragb\u00ad1234567890XYZ",        # soft hyphen (PDF)
        "sk-ragb\u20601234567890XYZ",        # word joiner
        "\u200b" + KEY + "\u200b",
    ]
    for paste in pastes:
        assert clean_pasted_api_key(paste) == KEY, repr(paste)


def test_key_header_chat_and_windows_wrapping_is_cleaned():
    pastes = [
        f"x-api-key: {KEY}",                 # Anthropic-style docs
        f"api-key: {KEY}",                   # Azure-style docs
        f"X-Api-Key:{KEY}",
        f"**{KEY}**",                        # markdown bold from chat
        f"<{KEY}>",                          # filled-in placeholder
        f'setx OPENAI_API_KEY "{KEY}"',      # Windows instructions
        f"set OPENAI_API_KEY={KEY}",
        f'$env:OPENAI_API_KEY="{KEY}"',      # PowerShell
        f"$env:OPENAI_API_KEY = '{KEY}'",
    ]
    for paste in pastes:
        assert clean_pasted_api_key(paste) == KEY, paste
    # Wrapping alone is still blank; '=' padding stays whole.
    assert clean_pasted_api_key("** **") == ""
    assert clean_pasted_api_key("<>") == ""
    assert clean_pasted_api_key("abc123==") == "abc123=="
    assert clean_pasted_api_key(KEY) == KEY


def test_gateway_address_chat_and_env_wrapping_is_cleaned():
    pastes = [
        f"<{ADDR}>",
        f"**{ADDR}**",
        f"[my gateway]({ADDR})",            # markdown link
        f"[{ADDR}]({ADDR})",
        f"OPENAI_BASE_URL={ADDR}",
        f'export OPENAI_BASE_URL="{ADDR}"',
        f"base_url: {ADDR}",
        "\ufeff" + ADDR,
        "http://local\u200bhost:8080/v1",
    ]
    for paste in pastes:
        assert clean_gateway_endpoint(paste) == ADDR, paste
    # A markdown link never smuggles a non-http(s) scheme in.
    for bad in ("[x](javascript:alert(1))", "[x](file:///etc/passwd)",
                "** **", "<>"):
        try:
            clean_gateway_endpoint(bad)
        except ValueError:
            pass
        else:  # pragma: no cover - failure message
            raise AssertionError(f"accepted {bad!r}")


def test_folder_path_invisible_and_chat_wrapping_is_cleaned(
        tmp_path, monkeypatch):
    # Isolated runner: tmp_path sits inside the copied install,
    # so point the refusal roots elsewhere (RAF-B pattern).
    from backend import config as backend_config
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.setattr(backend_config, "PROJECT_ROOT", elsewhere)
    monkeypatch.setattr(backend_config, "DATA_HOME", elsewhere)
    monkeypatch.setattr(backend_config.settings, "WORKSPACE_ROOT",
                        str(elsewhere))
    folder = tmp_path / "my app"
    folder.mkdir()
    pastes = [
        "\ufeff" + str(folder),
        str(tmp_path) + "/\u200bmy app",
        f"**{folder}**",
        f"<{folder}>",
    ]
    for paste in pastes:
        assert validate_grant_path(paste) == folder.resolve(), repr(paste)
    # A real folder name's ZWJ is part of the name, never stripped.
    assert clean_folder_path_input("/tmp/a\u200db") == "/tmp/a\u200db"
    # Refusals still run on the cleaned path.
    for bad in ("**/**", "<%NOSUCHVAR%\\x>", "\ufeff%NOSUCHVAR%\\x"):
        try:
            validate_grant_path(bad)
        except FolderGrantError:
            pass
        else:  # pragma: no cover - failure message
            raise AssertionError(f"accepted {bad!r}")

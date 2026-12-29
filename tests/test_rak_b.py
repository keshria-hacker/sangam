"""RAK-B: beginner journeys beyond RAJ-B (fresh probe, RAJ seam).

Reproduced first on f26a40f29:
- An API key pasted as a sentence ("Your API key is …",
  "Your secret key is: …"), with a sentence full stop glued on,
  inside a JSON snippet with other fields, as a YAML list line,
  or inside the OpenAI client line from setup docs saved the
  wrapping as part of the key, so the connection check told the
  beginner their exact key was wrong.
- A username pasted with its label ("Username: beginner",
  "username=beginner") refused with a format message.
- A pairing code pasted with its label / sentence stop refused,
  and the phone pair box itself capped typing at 6 characters,
  so the grouped "123-456" RAJ-B accepted on submit could never
  be typed whole (the last digit was silently dropped).
- A gateway address pasted as ``url = "…"`` or with its label
  ("Gateway address: …"), or copied from the files/batches
  endpoint docs, probed a nonsense address / refused.
- A folder pasted as a terminal line ("cd /path") was
  "not found".
- Settings search dead-ended on "battery", "app lock",
  "daily summary" / "morning briefing" and "image quality".

Invariants: cleaning only undoes the paste shape — wrong keys,
codes and non-http gateways still refuse in the same plain
words; only known secret/address field names are extracted,
never arbitrary text mined for a value.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
_JS = _ROOT / "mainfiles/frontend/js"


def _read(rel: str) -> str:
    return (_JS / rel).read_text(encoding="utf-8")


SETTINGS_PAGE = _read("features/settings/settings_page.js")
SCHEMA_JS = _read("shared/settings_schema.js")
PAIR_JS = _read("features/auth/pair.js")
AUTH_JS = _read("features/auth/auth.js")

KEY = "sk-" + "a1b2c3d4e5f6g7h8"


def test_api_key_sentence_and_snippet_paste():
    from backend.provider_keys import clean_pasted_api_key as clean

    for shape in (
            "Your API key is {k}",
            "Your secret key is: {k}",
            "API key: {k}.",
            "{k}.",
            '- api_key: {k}',
            '{{"key": "{k}", "model": "gpt-4o"}}',
            '{{"api_key": "{k}", "base_url": "https://x.example/v1"}}',
            'client = OpenAI(api_key="{k}")',
            "OpenAI(api_key='{k}')",
    ):
        assert clean(shape.format(k=KEY)) == KEY, shape
    # Arbitrary text is never mined for a value.
    assert clean(f"the answer is {KEY} today") != KEY
    assert clean('{"note": "hello", "model": "gpt-4o"}') != "hello"


def test_username_label_paste():
    from backend.schemas import clean_username_paste

    for shape in ("Username: beginner", "username=beginner",
                  "user: beginner", "Your username is beginner",
                  "username: beginner."):
        assert clean_username_paste(shape) == "beginner", shape
    # A name that merely starts with a label word stays whole.
    assert clean_username_paste("usernamex") == "usernamex"
    assert clean_username_paste("user.name") == "user.name"
    # The sign-in page cleans the same label shape.
    assert "username|user" in AUTH_JS


def test_pair_code_label_paste_and_box_length():
    from backend.lan_pairing import PAIRINGS, Pairing, find_pairing_by_code

    pairing = Pairing(user_id="u1", device_name="Phone", code="123456")
    PAIRINGS[pairing.pairing_id] = pairing
    try:
        for typed in ("Code: 123456", "123456.", "pair code 123456",
                      "Your code is 123-456"):
            assert pairing.verify_code(typed), typed
            assert find_pairing_by_code(typed) is pairing, typed
        assert not pairing.verify_code("Code: 123457")
    finally:
        PAIRINGS.pop(pairing.pairing_id, None)
    # The phone box must let grouped/labelled typing in whole:
    # maxlength=6 silently dropped the last digit of "123-456".
    assert 'maxlength="6"' not in PAIR_JS
    assert 'pattern="[0-9]{6}"' not in PAIR_JS


def test_gateway_label_and_endpoint_paste():
    from backend.gateway_config import clean_gateway_endpoint as clean

    assert clean('url = "http://localhost:8080/v1"') == \
        "http://localhost:8080/v1"
    assert clean("Gateway address: http://localhost:8080/v1") == \
        "http://localhost:8080/v1"
    assert clean("https://api.example.com/v1/files") == \
        "https://api.example.com/v1"
    assert clean("https://api.example.com/v1/batches") == \
        "https://api.example.com/v1"
    # A LAN host named url with a port is still an address.
    assert clean("url:8080/v1") == "http://url:8080/v1"
    try:
        clean("Gateway address: ftp://api.example.com/v1")
    except ValueError as exc:
        assert "http" in str(exc) or "address" in str(exc)
    else:
        raise AssertionError("ftp gateway label paste was accepted")


def test_folder_terminal_line_paste():
    from backend.folder_grants import clean_folder_path_input as clean

    assert clean("cd /home/me/docs") == "/home/me/docs"
    assert clean(r"cd C:\Users\me\Documents") == r"C:\Users\me\Documents"
    assert clean('cd "/home/me/my docs"') == "/home/me/my docs"
    # A relative name is never widened by the cd strip.
    assert clean("cd docs") == "cd docs"


def test_settings_search_fresh_dead_ends():
    # "battery" gets an honest no-switch guide.
    assert "no battery" in SETTINGS_PAGE
    assert "battery" in SETTINGS_PAGE
    # "app lock" lands on the fingerprint/lock guide.
    assert "app lock" in SETTINGS_PAGE
    # "daily summary" / "morning briefing" land on Telling.
    assert "daily summary" in SETTINGS_PAGE
    assert "morning briefing" in SETTINGS_PAGE
    # "image quality" resolves to the image rows via synonyms.
    assert "quality" in SCHEMA_JS

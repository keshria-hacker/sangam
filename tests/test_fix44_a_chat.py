"""FIX44-A pins: chat/output/composer premium, next layer.

Measured before (probe_fix44_a, real backend + Chromium): the phone
message More menu was in-flow — opening it grew the actions row
44->642px at 390 (826px at 320) and the reply 435->1033px, a
transparent wrap of 20 buttons pushing the conversation away. The
code More menu at 320 ended at y=560, 27px under the composer top
(533). Desktop action buttons carried words (Copy 75 + Regenerate
114 + More 75px) where Claude/ChatGPT show quiet icons. Code that
stopped inside its fence without a length flag got a warning but
no Continue, and suggestion chips could still arrive via the
model/cached path for that unfinished code. A plain reply showed
"Writing…" above the stream, then it vanished at Done and shifted
the reply up; long waits read "125.4s".
"""
import os
import re
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
sys.path.insert(0, str(ROOT / "tests"))
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
VIEW = (FE / "js/features/chat/message_view.js").read_text(encoding="utf-8")
MD = (FE / "js/shared/markdown.js").read_text(encoding="utf-8")


def test_css_brace_balanced():
    clean = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
    assert clean.count("{") == clean.count("}")


def test_message_more_menu_overlays_at_every_width():
    # The overlay rules are no longer inside the desktop media query:
    # they precede it, and the width fits a 320px phone.
    overlay = CSS.index(".msg-more-menu{position:absolute;")
    desktop = CSS.index("@media (min-width:641px){", overlay)
    assert overlay < desktop
    assert "width:min(280px,calc(100vw - 24px))" in CSS
    assert ".msg-more-menu.msg-more-menu-up" in CSS
    # Flip/cap-to-composer logic runs on phones too.
    assert "if (open) { // FIX44-A: anchored/flipped on phones too" in VIEW
    assert "window.innerWidth >= 641" not in VIEW.split(
        "const setOpen")[1].split("const dismiss")[0]


def test_code_menu_flips_above_composer():
    assert ".code-more-menu-up{top:auto;bottom:calc(100% + 6px);}" in CSS
    assert "code-more-menu-up" in MD
    assert "querySelector('.composer')" in MD


def test_action_labels_icons_by_default_words_stay_a_choice():
    core = (FE / "js/shared/settings_core.js").read_text(encoding="utf-8")
    schema = (FE / "js/shared/settings_schema.js").read_text(encoding="utf-8")
    backend = (ROOT / "mainfiles/backend/schema_migration.py").read_text(
        encoding="utf-8")
    assert '["messageActionLabels","select","icons",["words","icons"]]' in core
    entry = schema[schema.index("key: 'messageActionLabels'"):].split("category:")[0]
    assert "default: 'icons'" in entry
    assert '"messageActionLabels": {"type": "select", "default": "icons",' \
        in backend
    # Words still render when chosen; aria names never depended on it.
    assert 'data-message-action-labels="icons"' in CSS
    assert 'aria-label="Copy message"' in VIEW


def test_incomplete_code_gets_continue():
    # Notice offers Continue (same button/handler as a length cut)…
    notice = VIEW[VIEW.index("msg-code-incomplete-notice"):]
    notice = notice[:notice.index("node.innerHTML")]
    # P51B85-B: wording/button follow the canContinue gate.
    assert "continueNextStep" in notice
    assert "continue-reply-btn" in notice
    assert "canContinue ?" in notice
    # …and continueResponse accepts it, not only truncated replies.
    gate = CHAT[CHAT.index("function continueResponse"):]
    gate = gate[:gate.index("const model = response.model")]
    assert "incompleteCode" in gate
    assert "generation?.truncated !== true && !incompleteCode" in gate
    # Styled like the length-limit Continue, hidden while generating.
    assert ".msg-code-incomplete-notice .continue-reply-btn{" in CSS
    assert ":is(.msg-truncated-notice,.msg-code-incomplete-notice)" in CSS


def test_no_suggestion_chips_for_incomplete_code(tmp_path, monkeypatch):
    from test_p7_13_chat_depth import _api_client, _auth, _seed_chat

    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "fix44a_chips")
    chat_id, _uid, _ids = _seed_chat("fix44a_chips", model="", messages=[
        ("user", "write a snake game"),
        ("assistant", "Here is the game:\n\n```python\nimport pygame\n"
                      "while True:\n    move_snake()")])
    r = client.post(f"/api/chats/{chat_id}/follow-up-suggestions",
                    headers=h, json={})
    assert r.status_code == 200, r.text
    assert r.json()["suggestions"] == []
    assert r.json()["source"] == "incomplete"


def test_thinking_writing_line_and_elapsed_words():
    phase = VIEW[VIEW.index("export function setThinkingPhase"):]
    phase = phase[:phase.index("export function showReasoningInNode")]
    # P51-B owner order: one Thinking headline, writing is a step
    # inside, panel stays reachable while reply streams.
    assert "writing: 'Thinking…'" in phase
    assert "section.hidden = true" not in phase
    assert "!section.dataset.userToggled" in phase
    # Minutes past a minute instead of a stopwatch reading.
    # P51B5-A: whole seconds are rounded first ("1m 60s" fix).
    assert "Math.floor(whole / 60)" in phase
    assert "`Thought for ${took}`" in phase

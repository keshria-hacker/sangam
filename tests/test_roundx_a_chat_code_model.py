"""Round X lane A — chat/code/model/voice customer journeys.

Brief invariants: draft/work never lost or threatened without cause;
every visible chat control is clickable where it paints; choosing a
model returns the person to their message; errors stay plain.

Reproduced in real Chromium (desktop 1280 + phone 390, mock model,
fake mic, no live provider) before fixing:

1. Chat tools menu painted UNDER the first message bubble on
   desktop: elementFromPoint at the centre of "Find in chat" hit
   the user bubble, and a real click timed out intercepted. Cause:
   the compare bar's desktop translateX(-5px) creates a stacking
   context with no layer of its own, trapping the menu (z-menu)
   below the conversation. Phone was unaffected (no transform).
2. Choosing a model with a draft waiting landed focus on the model
   button: pressing Enter reopened the picker instead of sending,
   and typing went nowhere.
3. Code workspace Open demanded "Discard and open" for unsaved
   code before checking the file exists; a missing/outside file
   then errored, reading as the code being thrown away for
   nothing (the editor text in fact survived).

Judge pass (tried to break, held): failed send keeps draft with
plain Retry; wide table/code scroll regions are keyboard-focusable
labelled regions; code Run success/error plain; attachment type
refusal plain, preview/remove keep draft; dictation cancel and
no-hearing keep draft; voice record with no speech engine says so
plainly and sends nothing; model search no-results plain; Esc
returns focus (model picker, message menu, edit cancel, sources);
edit-save branch keeps the original chat's draft (per-chat draft,
visible again on return and after reload); code save/open outside
the workspace refused in plain words; empty Run/Save/Read-aloud
say what to do first.
"""
from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_CSS = (_ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
_MODELS = (
    _ROOT / "mainfiles/frontend/js/features/models/models.js"
).read_text(encoding="utf-8")
_CODE = (
    _ROOT / "mainfiles/frontend/js/features/code-agent/code-agent.js"
).read_text(encoding="utf-8")


def test_chat_tools_bar_has_its_own_layer_above_messages():
    rule = re.search(r"\.chat-compare-bar\{([^}]*)\}", _CSS)
    assert rule, "chat-compare-bar rule missing"
    body = rule.group(1)
    # The transform that traps the menu still exists on desktop, so
    # the bar itself must carry position + the menu layer.
    assert "transform:translateX(-5px)" in _CSS
    assert "position:relative" in body
    assert "z-index:var(--z-menu)" in body
    # Seam judge: the floating split-panel Close overlaps the bar
    # when a side panel is open, so it must paint above the bar or
    # Chat tools intercepts its click (browser-release failure).
    assert ".tool-split-close{top:var(--space-5)" in _CSS
    assert "inset-inline-end:var(--space-5);z-index:var(--z-sticky)" in _CSS


def test_choosing_a_model_with_a_draft_returns_to_the_message_box():
    choose = _MODELS[_MODELS.index("choose: (model) => {"):]
    choose = choose[: choose.index("},")]
    assert "closest('.composer')" in choose
    assert "input?.value.trim()" in choose
    assert "input.focus" in choose
    # No draft keeps the deliberate button focus; Esc/Back paths are
    # separate and still return to the button.
    assert "elements.modelSelectorBtn.focus()" in choose
    assert "closeModelForBack" in _MODELS


def test_code_open_reads_the_file_before_asking_to_discard():
    handler = _CODE[_CODE.index("querySelector('#caHumanOpen')"):]
    handler = handler[: handler.index("const humanSave")]
    fetch_at = handler.index("workspace/preview")
    confirm_at = handler.index("Discard unsaved changes?")
    assert fetch_at < confirm_at, (
        "Open must prove the file opens before asking to discard "
        "unsaved code"
    )
    # Cancelling the discard keeps the code and says so plainly;
    # the editor is only replaced after both steps pass.
    assert "Kept your unsaved code" in handler
    assert handler.index("humanCode.value = data.content") > confirm_at

"""FIX24-UI pins: uploads queue, one footer/edit row, shortcuts scroll.

Geometry proven by tests/e2e/probe_fix24_ui.py +
probe_fix24b_ui.py + probe_fix24c_ui.py (real backend + Chromium,
1440/1024/768/390, internal shots only). Measured before at
1440x900: attaching 5 files kept 2 chips and failed 3 with
"Too many concurrent upload requests (limit 2 per user / 8
total)" (uploads fired all at once); budget dialog Compact
(y577 left) and Close (y629 right) on two ragged rows, dialog
540x477; message-edit Save/Cancel 29px/12px floating mid-row,
Save before Cancel, hint after them; shortcuts modal clipped
39 rows at 85vh with no scroll (rows past ~17 unreachable),
plain-text keys 4px off the title edge; queued chip 206px
beside 169px uploading chips; long filename wrapped the toast
title to three lines (320x114). After: 5 chips, 2 uploading +
3 "Waiting to upload…", 0 error toasts; budget footer one row
(y592), dialog 540x401; edit hint left, Cancel+Save 36px/13px
on the edit-box edge; shortcuts grid scrolls (1706 in 686,
last row reachable), key pills on the title edge; chips one
212px width; toast title one line. Phone composer 374x134
unchanged (CSS >=641px except the shortcuts scroll fix, which
only un-clips; the upload queue is geometry-neutral).
"""
import re
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
STYLE = (ROOT / "mainfiles/frontend/css/style.css").read_text(
    encoding="utf-8")
CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(
    encoding="utf-8")
MSG = (ROOT / "mainfiles/frontend/js/features/chat/message_view.js"
       ).read_text(encoding="utf-8")


def test_brace_balanced():
    clean = re.sub(r"/\*.*?\*/", "", STYLE, flags=re.S)
    assert clean.count("{") == clean.count("}")


def test_uploads_queue_behind_two_slots():
    # Server allows 2 concurrent uploads per user; extras queue
    # instead of failing, say so on the chip, and a chip removed
    # while queued never uploads. Slots always release.
    assert "let uploadSlots = 2;" in CHAT
    assert "await acquireUploadSlot();" in CHAT
    assert "if (!retained()) { releaseUploadSlot(); return; }" in CHAT
    assert "} finally {\n        releaseUploadSlot();" in CHAT
    assert "queued: !isAudio" in CHAT
    assert "'Waiting to upload…'" in CHAT


def test_budget_dialog_one_footer_row():
    assert "footer.prepend(compactBtn);" in CHAT
    assert "btn-secondary chat-budget-compact" in CHAT
    assert ".chat-budget-dialog .chat-budget-compact{" \
        "margin-right:auto;}" in SURFACES


def test_edit_row_hint_left_cancel_save_corner():
    body = MSG.split("Enter saves")[0]
    assert body.rindex("settings-hint") > \
        body.rindex("msg-edit-actions")
    tail = MSG.split("Enter saves", 1)[1]
    assert tail.index("msg-edit-cancel") < \
        tail.index("msg-edit-save")
    assert ".msg.user .msg-edit-actions button{min-height:36px;" \
        in STYLE
    assert ".msg.user .msg-edit-actions .settings-hint{" \
        "margin-right:auto;}" in STYLE


def test_shortcuts_scrolls_and_key_pills():
    assert ".shortcuts-grid{overflow-y:auto;min-height:0;}" in STYLE
    assert ".shortcut-row{padding-inline:0;}" in STYLE
    assert ".shortcut-row kbd{font-family:var(--font-mono);" in STYLE


def test_chip_one_width_and_toast_title_one_line():
    assert ".file-chip{width:212px;}" in STYLE
    assert ".toast-text strong{white-space:nowrap;overflow:hidden;" \
        in STYLE

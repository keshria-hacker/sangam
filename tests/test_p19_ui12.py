"""P19-UI12 round-12 pins: everything-functional unseen states.

Fresh-eyes audit (data-filled/empty/error/loading/long/many/narrow/
touch/dark/HC/keyboard/reduced-motion/offline) found, beyond rounds
1-11: share-link copy claimed success even when the clipboard write
failed (agent hub + quick notes), copy-rewrite and auto-copy failed
silently, MCP disable/delete swallowed errors and refreshed as if
done, several destructive deletes had no confirmation and/or no
error path (diary entry, email draft, watched folder — which also
removes mirrored files — tool server, CalDAV account, forgotten
memory, security allowlist), the chat thinking elapsed seconds sat
inside an aria-live region (announced every second), the dictation
timer and two QR canvases had names screen readers cannot use,
hover-only controls stayed invisible-but-tappable on touch
(message actions, chat menu; settings Reset was an invisible tap
target at default), more lists truncated silently (diagnosis
breaks/hotspots/pairs/edges, poster pictures, feed entries,
inspector live runs + proof claims, generated outline sections,
top memories), a few error states had no alert/retry, and four
raw-fetch fallbacks still said "Request failed (NNN)".
Behaviour is proven by the Chromium probe in the batch record;
these pins stop regression.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_copy_never_claims_false_success():
    hub = _read("js/features/agents/hub.js")
    assert "Share link copied" in hub
    assert "could not be copied" in hub
    assert "share_path}`).catch(() => {})" not in hub
    everyday = _read("js/features/home/everyday.js")
    assert "could not be copied" in everyday
    assert "writeText(new URL(res.url, location.origin).href).catch(() => {})" not in everyday
    msg = _read("js/features/chat/message_view.js")
    assert "Rewrite could not be copied" in msg
    chat = _read("js/features/chat/chat.js")
    assert "Reply could not be copied" in chat


def test_mcp_disable_delete_report_failure():
    lib = _read("js/features/library/library.js")
    assert "Could not turn that server off" in lib
    assert "Could not remove that server" in lib
    assert "apiDelete(`/mcp-servers/${srv.id}`).catch(() => {})" not in lib


def test_destructive_deletes_confirm_and_report():
    hub = _read("js/features/agents/hub.js")
    assert "Delete diary entry" in hub and "Diary entry could not be deleted" in hub
    assert 'aria-label="Delete diary entry ${escapeHtml(e.title)}"' in hub
    email = _read("js/features/email/email.js")
    assert "Delete this draft?" in email and "Draft could not be deleted" in email
    wf = _read("js/features/knowledge/watched_folders.js")
    assert "showConfirmDialog" in wf and "mirrored files" in wf
    tools = _read("js/features/library/tools.js")
    assert "showConfirmDialog" in tools and "Delete this tool server?" in tools
    everyday = _read("js/features/home/everyday.js")
    assert "Remove this CalDAV account?" in everyday
    assert "CalDAV account could not be removed" in everyday
    mem = _read("js/features/settings/memory-ui.js")
    assert "showConfirmDialog" in mem and "Forget this memory?" in mem
    sec = _read("js/features/security/security.js")
    assert "Allowlist target could not be deleted" in sec


def test_timers_and_qr_names_usable():
    # P46-CHAT: the elapsed span lives in the message_view template;
    # the ticking seconds stay aria-hidden there.
    view = _read("js/features/chat/message_view.js")
    assert '<span class="think-elapsed" aria-hidden="true"></span>' in view
    index = _read("index.html")
    assert 'id="dictTimer" role="timer"' in index
    devices = _read("js/features/settings/devices.js")
    assert 'role="img" aria-label="Pairing QR code"' in devices
    sec = _read("js/features/settings/security.js")
    assert 'role="img" aria-label="Authenticator enrolment QR code"' in sec


def test_touch_reveals_hover_only_controls():
    css = _read("css/style.css")
    assert "@media (hover:none){.msg-actions,.chat-item-menu-btn{opacity:1;}" in css
    assert ".chat-item-menu-btn{width:40px;height:40px;}" in css
    # Invisible settings Reset must not be a tap target at default.
    # (FIX37-C: rule lives in surfaces.css; visibility:hidden also
    # removes it from tab order / screen-reader list at default.)
    surfaces = _read("css/surfaces.css")
    assert ".sp-reset-btn{opacity:0;visibility:hidden;pointer-events:none;}" in surfaces
    assert ".sp-setting-row:has(.sp-changed-dot:not(.hidden)) .sp-reset-btn{opacity:1;visibility:visible;pointer-events:auto;}" in surfaces


def test_silent_caps_say_showing():
    kn = _read("js/features/knowledge/knowledge.js")
    assert "Showing the first 10 of" in kn  # diagnosis layer breaks
    assert "Showing the first 8 of" in kn  # hotspots / coupled pairs
    assert "more import edges" in kn
    assert "Showing the first 20 of" in kn  # feed entries
    poster = _read("js/features/design/poster-canvas.js")
    assert "Showing the first 24 of ${pictures.length} pictures" in poster
    insp = _read("js/features/inspector/inspector.js")
    assert "Showing 5 of ${runs.length} live runs." in insp
    assert "Showing the first 12 of" in insp
    learn = _read("js/features/learn/learn.js")
    assert "kept the first 12" in learn
    hub = _read("js/features/agents/hub.js")
    assert "Showing the 5 memories that help most of" in hub


def test_error_states_alert_and_retry():
    hub = _read("js/features/agents/hub.js")
    assert "data-knowledge-retry" in hub
    everyday = _read("js/features/home/everyday.js")
    assert "data-activity-retry" in everyday
    assert "data-caldav-retry" in everyday
    sec = _read("js/features/security/security.js")
    assert 'role="alert"' in sec


def test_plain_fallback_wording():
    for rel in (
        "js/features/approvals/strip.js",
        "js/features/settings/actions_filters.js",
        "js/features/settings/distribution.js",
        "js/features/security/security.js",
    ):
        body = _read(rel)
        assert "Request failed" not in body, rel
        assert "Something went wrong. Try again." in body, rel

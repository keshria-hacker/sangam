"""P18-UI11 round-11 pins: unseen states (long/many/narrow/dark/HC).

Fresh-eyes audit found: keyboard focus on text fields was border
colour only (input:focus outline:none outranked the global ring),
forced-colours stripped shadow focus + background-only state, gallery
actions were hover-only and the image click-only, the focus timer
announced every second, superseding a learning used native browser
prompts, several lists silently truncated (life 100, mind map 60,
domain nodes 20, extract outline 30, run steps 100, pinned models
40, gallery 60), a split-bill line that did not parse vanished from
the total, QR download saved a blank picture, copy buttons were
silent, teach/habit/prompt-ide errors had no retry, generic server
wording reached beginners verbatim, toasts vanished while being
read, life/habit delete was one irreversible click, plan approval
with every step skipped only earned a server error, and a batch of
per-item buttons (devices, tokens, approvals...) were unnamed.
Behaviour is proven by the Chromium probe in the batch record;
these pins stop regression.
"""
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_focus_ring_and_forced_colours():
    css = _read("css/style.css")
    assert ":root :is(input,select,textarea):focus-visible" in css
    assert "@media (forced-colors: active)" in css
    assert '[aria-selected="true"]' in css
    assert "outline:2px solid CanvasText !important" in css
    # Gallery actions reachable without hover (keyboard + touch).
    # RO-E: Image Studio rules live in deferred surfaces.css.
    surfaces = _read("css/surfaces.css")
    assert ".gallery-item:focus-within .gallery-item-actions" in surfaces
    assert "@media (hover:none){.gallery-item-actions{opacity:1;}}" in surfaces
    # Narrow everyday/life forms: controls shrink, textareas fill.
    assert ".calendar-io :is(input,select){min-width:0; max-width:100%;}" in SURFACES
    assert ".calendar-panel textarea{width:100%;" in SURFACES


def test_gallery_keyboard_and_named_actions():
    img = _read("js/features/image/image.js")
    assert 'class="gallery-open" aria-label="Open image:' in img  # real button; img role kept
    assert "querySelector('.gallery-open')" in img  # native button: Enter/Space built in
    assert 'aria-label="Download image:' in img
    assert "Showing the newest ${g.length} of ${totalImages} images." in img


def test_everyday_tools_truthful_states():
    life = _read("js/features/calendar/life.js")
    # Timer must not announce every second.
    assert 'data-ev-focus-clock aria-live' not in life
    assert 'role="timer"' in life
    # Split bill names unread lines instead of dropping them silently.
    assert "could not be read and ${skipped.length === 1 ? 'was' : 'were'} left out" in life  # P51B89-C: grammar-aware
    # QR: named canvas, no blank download.
    assert 'role="img"' in life and "data-ev-qr-ready" not in life
    assert "evQrReady" in life
    assert "Make the QR code first, then download it." in life
    # Copy buttons answer back; plain strength words; plain Go label.
    assert "Result copied." in life and "Password copied." in life
    assert "Very strong" in life and ">Go</button>" not in life
    # Habits loading/error, life cap note, delete confirmations.
    assert 'role="status">Loading habits' in life
    assert "data-ev-habits-retry" in life
    assert "Showing ${data.entries.length} of ${total} entries." in life  # P19-EVERYDAY: exact total + show-more replaces fixed cap note
    assert life.count("showConfirmDialog") >= 2
    # Irrelevant PDF fields greyed out; generic error plain.
    assert "syncPdfFields" in life
    assert "Request failed (" not in life


def test_learnings_inline_supersede_and_retry():
    ln = _read("js/features/knowledge/learnings.js")
    assert "window.prompt" not in ln
    assert "data-supersede-slot" in ln and "Save replacement" in ln
    assert 'aria-label="Supersede ${escapeHtml(row.title)}"' in ln
    assert 'aria-label="Apply helper ${escapeHtml(h.title)}"' in ln
    assert "data-ln-retry" in ln
    assert "Record the first decision in the form below." in ln


def test_knowledge_teach_and_caps():
    kn = _read("js/features/knowledge/knowledge.js")
    assert "data-kn-teach-retry" in kn
    assert "TEACH_NAMES" in kn
    assert 'role="status">Loading domain view' in kn
    assert 'role="status">Loading mind map' in kn
    assert "Showing the first ${nodes.length} of ${allNodes.length}." in kn
    assert "Showing the first 60 of" in kn
    assert "Outline shows the first 30 of" in kn


def test_plain_generic_errors_and_toast_pause():
    http = _read("js/shared/http.js")
    assert "Something went wrong in Sangam. Try again." in http
    assert "Request validation failed" in http  # mapped, not shown raw
    toast = _read("js/shared/toast.js")
    assert "mouseenter" in toast and "focusin" in toast


def test_named_per_item_buttons():
    checks = {
        "js/features/agents/hub.js": [
            'aria-label="Remove knowledge source',
            # RZ-C: label names the plain tool words, not the raw id.
            'aria-label="Approve: ${escapeHtml(plainToolName(t.tool))}"',
            'aria-label="Deny: ${escapeHtml(plainToolName(t.tool))}"',
            'aria-label="Revoke stored choice for',
        ],
        "js/features/create/writing_studio.js": [
            'aria-label="Accept suggestion for',
            'aria-label="Reject suggestion for',
        ],
        "js/features/home/home.js": [
            'aria-label="Open ${escapeHtml(s.title)}"',
            'aria-label="Dismiss suggestion ${escapeHtml(s.title)}"',
        ],
        "js/features/routing/routes.js": [
            'aria-label="Approve evaluation task',
            'aria-label="Run evaluation task',
        ],
        "js/features/runs/evalsuites.js": [
            'aria-label="Open test suite',
        ],
        "js/features/settings/devices.js": [
            'aria-label="Approve pairing for',
            'aria-label="Revoke device',
        ],
        "js/features/settings/security.js": [
            'aria-label="Revoke API token',
            'aria-label="Remove model alias',
        ],
        "js/features/setup-presets/setup_presets.js": [
            'aria-label="Preview preset',
            'aria-label="Undo preset',
        ],
        "js/features/work/prompt-ide.js": [
            'aria-label="Reopen saved run:',
            "data-pi-history-retry",
            "data-pi-dataset-retry",
        ],
    }
    for rel, needles in checks.items():
        body = _read(rel)
        for needle in needles:
            assert needle in body, (rel, needle)


def test_caps_and_plan_and_quiz_words():
    runs = _read("js/features/runs/runs.js")
    assert "Showing the first 100 of ${steps.length} steps." in runs
    prefs = _read("js/features/settings/preferences_section.js")
    assert "models.filter((m) => pinned.includes(m.id)" in prefs
    assert "Showing ${shown.length} of ${matches.length} matching models" in prefs
    assert "matches.slice(0, 40)" in prefs
    plan = _read("js/features/code-agent/code-agent.js")
    assert "Every step is skipped" in plan
    assert "approveBtn.disabled = allSkipped || emptyStep" in plan
    learn = _read("js/features/learn/learn.js")
    assert "'correct ✓' : 'not correct ✗'" in learn

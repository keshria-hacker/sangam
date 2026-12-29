"""REQ-LAWS (owner-law re-test, 2026-12-16): agent approval defects.

Chromium evidence at HEAD 4da1eee1: in Agent mode the approval card's
Approve button was clipped off-card and unclickable (nowrap .rl-args
in a no-wrap flex row), the approval strip's first words hid under
the fixed sidebar toggle when the sidebar was closed, approvals spoke
raw tool names ("Approve create_automation?"), and finished agent
actions had no Undo button (the server undo descriptor sat buried in
raw JSON). These pins stop regression; behaviour is proven by the
Chromium re-probe in the batch record.
"""
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_approval_card_wraps_and_buttons_stay_whole():
    # RAK-F: approval-gate CSS deferred to surfaces.css.
    css = _read("css/surfaces.css")
    assert ".rl-approval{display:flex; align-items:center; gap:var(--space-5); flex-wrap:wrap;" in css
    assert ".rl-approval-main{flex:1 1 220px; min-width:0; overflow-wrap:anywhere;}" in css
    assert ".rl-approval .rl-args{white-space:normal;" in css
    assert ".rl-approval-btns{margin-left:auto; display:flex; gap:var(--space-4); flex:none;}" in css


def test_approval_strip_clears_sidebar_toggle_and_wraps():
    assert ".app-shell.sidebar-closed .approval-strip{padding-left:calc(var(--space-24) + var(--space-4));}" in SURFACES  # 56px lane, token form (slop gate)
    assert ".approval-strip-main .settings-hint{overflow-wrap:anywhere;" in SURFACES


def test_approvals_speak_plain_words():
    utils = _read("js/shared/utils.js")
    assert "export function plainToolName(name)" in utils
    assert "create_automation: 'set up an automation draft'" in utils
    strip = _read("js/features/approvals/strip.js")
    assert "Allow Sangam to ${escapeHtml(plainToolName(item.tool))}?" in strip
    assert "Approve ${escapeHtml(item.tool" not in strip
    runlog = _read("js/shared/runlog.js")
    # Q1-CALM: plain ask with the recognisable subject, raw JSON
    # one click deeper.
    assert "Allow Sangam to ${escapeHtml(plainToolName(step.tool))}" in runlog
    assert "plainToolSubject(step.tool_args)" in runlog
    assert "Approval needed:</strong> <code>" not in runlog


def test_agent_result_offers_undo():
    runlog = _read("js/shared/runlog.js")
    assert "parsed?.undo?.kind === 'delete'" in runlog
    assert "undoBtn.textContent = 'Undo';" in runlog
    assert "await apiDelete(undoPath);" in runlog
    # Plain result summary, technical JSON stays in the details.
    assert "'Done' : 'Something went wrong'" in runlog

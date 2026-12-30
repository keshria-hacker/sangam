"""FIX37-C screens/content/buttons/a11y (probe_fix37_screens.py).

New angles vs fix36: filled long/no-space content lists, form-error
announcement, density/font variants, hover/title-only info,
opacity-blended AA, coarse target width in filled lists, toast +
destructive-confirm focus. Measured (390/320/1440, real backend):

1. Long content spilled: project Open buttons to R506/R592 at
   390/320 (btn-sm nowrap), agent-card actions to R651
   (.hub-actions never wrapped). Names wrap; actions wrap.
2. Coarse width: Pin/Delete small buttons 39-42x44. btn-sm now
   min-width 44 on coarse pointers.
3. Confirm focus: callers disable the opener before confirming,
   dropping focus to <body> before the dialog opened; Escape left
   keyboard users at page top (Templates/Calendar delete, both
   widths). Shared confirm remembers last focused control and
   restores after the caller re-enables it, only if focus was lost.
4. Settings Reset at default was opacity:0 but still tabbable /
   in the screen-reader list (dozens of invisible no-ops).
   visibility:hidden until hover/row-focus/changed.
5. Disabled buttons 3.13-3.40:1 blended at 13px. Opacity
   .55 -> .75 (secondary) / .8 (primary/danger): ~4.8-6.0:1,
   still visibly dimmed.
6. Toast double announcement: role=status container wrapped
   role=alert error toasts. Each toast now carries its own
   status/alert role; container has none.
7. Title-only info: knowledge code chip explanation and Activity
   health status were hover-only. Chip gains sr-only note;
   health reads in the line ("health good").
8. Duplicate "Add task" x2 on an open project (plan vs tasks).
   Accessible names now say which list.

Verified not defects / constraints, unchanged: status-dot carries
role=img + aria-label; switch inputs are named "X on" with state;
card description title duplicates full DOM text; poster layer
titles name canvas layers (contrast flag is the probe's bg model —
cream text sits on the dark band); sr-only headings measure
cw1 by design; calendar month chips are cell-bound (31x44 at 320,
41x44 at 390 — 7 columns cannot give 44 width at 320) with full
title/aria name and 44 height; no spill/overflow/iOS-zoom-font/
range-color-file semantics/copy-pattern hits in census/variants;
forms focus the blamed field with aria-invalid (auth also
describedby). Density compact/roomy + font variants: no new spill.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_long_content_wraps():
    css = _read("css/surfaces.css")
    assert "[data-project-list] li>button{max-width:100%;white-space:normal;" in css
    assert ".hub-actions{flex-wrap:wrap;}" in css


def test_coarse_small_button_width():
    css = _read("css/surfaces.css")
    assert ".btn-sm{min-width:44px;}" in css


def test_confirm_focus_restore():
    js = _read("js/shared/confirm.js") + _read("js/shared/confirm_dialog.js")  # FIX43-D lazy dialog
    assert "let lastFocused = null;" in js
    assert "document.addEventListener('focusin'" in js
    assert "opener?.isConnected && !opener.disabled" in js
    assert "document.activeElement === document.body" in js


def test_reset_not_invisible_tab_stop():
    css = _read("css/surfaces.css")
    assert ".sp-reset-btn{opacity:0;visibility:hidden;pointer-events:none;}" in css
    assert (".sp-setting-row:hover .sp-reset-btn,"
            ".sp-setting-row:focus-within .sp-reset-btn"
            "{opacity:1;visibility:visible;pointer-events:auto;}") in css


def test_disabled_button_readability():
    css = _read("css/style.css")
    assert ".btn-secondary:disabled{opacity:.75;" in css
    assert ".btn-primary:disabled{opacity:.85;" in css
    assert ".btn-danger:disabled{opacity:.85;" in css
    assert ".btn-secondary:disabled{opacity:.55;" not in css


def test_toast_single_announcement():
    html = _read("index.html")
    assert '<div class="toast-container" id="toastContainer"></div>' in html
    js = _read("js/shared/toast.js")
    assert "role: (type === 'error' || type === 'warning') ? 'alert' : 'status'," in js


def test_title_only_info_spoken():
    kn = _read("js/features/knowledge/knowledge.js")
    assert '<span class="sr-only"> (${note})</span>' in kn
    runs = _read("js/features/runs/runs.js")
    assert "health ${escapeHtml(healthWord)}" in runs


def test_add_task_names_distinct():
    assert 'aria-label="Add task to project plan"' in _read(
        "js/features/knowledge/project_plan.js")
    assert 'aria-label="Add task to project tasks"' in _read(
        "js/features/knowledge/projects.js")

"""Round X lane C — workflow-canvas / life / goal inline-editor Back.

Brief invariants: Back with the workflow canvas, app form, life
entry editor, habit rename or goal editor open closes only that
editor; dirty asks the same discard question as Cancel/Close
(decline keeps the words and re-arms Back; newer words typed
while the question is open are never discarded under the first
answer); clean closes with focus back on the opener; a save/run
in flight refuses Back; manual close/save leaves no dead Back
(next Back is the previous tab, chat draft kept); navigating
away by tap then Back lands back on the editor's tab still
armed, never skipping it or leaving Sangam. Safety unchanged:
workflows/automations born off, nothing auto-sends or
auto-activates, closing never saves or runs anything.

Reproduced in real Chromium (390px coarse touch, isolated
backend, Asia/Kolkata) on base 5728df047: dirty Back from the
canvas (typed AI words), life editor and goal editor switched
to Chat and left each editor open unseen; habit rename had no
Back handling either; canvas had no Close button at all, and a
trigger-only change or typed AI/group/playground words left the
draft flag clean, so opening another canvas/app form discarded
them with no question (the app form also silently destroyed a
dirty canvas). Life/goal/habit Cancel discarded dirty words
silently, opening another life entry replaced typed words
silently, and a habit/goal list reload destroyed the open
editor. Verified after the fix at 390px and desktop 1280:
every invariant above, including save-in-flight refusal (life
PATCH delayed in-page), newer-words guard (app form), and
navigated-away return. Automations/Calendar/Email/Workflows
audited at 390px: no horizontal overflow, no unnamed visible
controls (sr-only file inputs excluded), no sub-44px targets;
desktop 1280 same sections overflow-free (shell chrome targets
are pre-existing, other lanes).

First load: the editors are lazy; only the shared suspend/pass
Back handling in focus_trap.js is eager. Measured with the
existing pin script: 452,668 -> 452,811 B gz (2,189 B headroom,
budget 455,000 unchanged; seam re-pins the three exact-pin
tests). Unchecked: live provider/mailbox legs, Windows/phone
retest, gate not passed, not perfect.
"""
from __future__ import annotations

import gzip
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_focus_trap_suspend_pass_never_dead_back():
    src = _read("js/shared/focus_trap.js")
    assert "result === 'suspend' || result === 'pass'" in src
    assert "if (result === 'suspend') overlays.unshift(close);" in src
    # Remaining overlays keep a Back entry after the switch lands.
    assert "if (overlays.length && !history.state?.sangamOverlay)" in src


def test_canvas_and_app_form_back_is_cancel():
    src = _read("js/features/workflows/workflows.js")
    assert "import { popOverlayHistory, pushOverlayHistory }" in src
    assert "function armCanvasBack(box, handler)" in src
    assert "canvasDisarms.set(box, armCanvasBack(box, cancelCanvas));" in src
    assert "canvasDisarms.set(canvas, armCanvasBack(canvas, cancelAppForm));" in src
    # A visible Close affordance, disabled while busy.
    assert 'id="wfCanvasCloseBtn"' in src
    assert "if (close) close.disabled = busy;" in src
    # Trigger-only and typed-word changes are unsaved changes.
    assert "(wf.trigger || 'manual') !== savedTrigger" in src
    assert "canvasWords() !== savedWords" in src
    assert "savedTrigger = wf.trigger || 'manual';" in src
    # App form asks before destroying a dirty canvas/form.
    assert src.count("Discard unsaved changes?") == 1
    assert "Discard your unsaved app form changes?" in src
    # Newer words during the question are kept, both editors.
    assert src.count("Your newer words were kept") == 2
    # Close restores the explainer and focus to the opener.
    assert "state.canvasTitle.textContent = 'How workflows work'" in src
    assert "`Open canvas for ${wf.name}`" in src
    # The tap-rearm must not resurrect a closed editor (dead Back).
    assert "let dead = false;" in src
    assert "if (!dead && !armed && box.isConnected)" in src


def test_life_and_habit_back_is_cancel_and_draft_kept():
    src = _read("js/features/calendar/life.js")
    assert "import { popOverlayHistory, pushOverlayHistory }" in src
    assert "function armInlineBack(form, handler)" in src
    assert "editorDisarm = armInlineBack(form, cancelEditor);" in src
    assert "armInlineBack(form, cancelRename)" in src
    # Cancel asks when dirty, same as Back; busy save refuses.
    assert "confirmDiscardInline(form, editorBaseline, 'entry')" in src
    assert "confirmDiscardInline(form, baseline, 'habit name')" in src
    assert src.count("if (form.dataset.busy) { rearm?.(); return; }") == 2
    # Opening another entry asks before replacing typed words.
    assert "confirmDiscardInline(open, editorBaseline, 'entry')" in src
    # A habit reload carries the open rename form over.
    assert "const openRenames = [...habitsEl.querySelectorAll(" in src
    assert "if (row) row.appendChild(form);" in src
    assert "Your newer words were kept" in src
    assert "let dead = false;" in src


def test_goal_back_is_cancel_and_draft_kept():
    src = _read("js/features/agents/hub.js")
    assert "function armInlineBack(form, handler)" in src
    assert "goalEditDisarms.set(goal.id, armInlineBack(form, cancelGoalEditor));" in src
    assert "confirmDiscardInline(form, baseline, 'goal')" in src
    assert "if (saveBtn.disabled) { rearm?.(); return; }" in src
    # A goals reload/selection carries the open editor over.
    assert "const openEdits = [...goalList.querySelectorAll('[data-goal-edit-form]')];" in src
    assert "item.appendChild(form);" in src
    # Save closes the editor and focus returns to Edit.
    assert "closeGoalEditor();" in src
    assert "let dead = false;" in src


def test_first_load_within_budget():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [_FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    names = {p.name for p in seen}
    assert not {"workflows.js", "life.js", "hub.js"} & names
    files = list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css",
        "js/vendor/marked.min.js", "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                for p in files)
    assert total == 421300, total  # Web layout and buttons, budget 455000
    assert 455_000 - total >= 600  # 626 B headroom; budget unchanged

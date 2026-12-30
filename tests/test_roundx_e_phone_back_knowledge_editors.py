"""Round X lane E — phone Back for remaining knowledge editors.

Testable invariants (brief): Back closes only the top editor;
dirty asks the same discard question as Cancel/Close; keeping
editing keeps the typed words and re-arms Back; a save in flight
refuses; manual close leaves no dead Back; focus returns to the
opener; the chat draft is untouched.

Reproduced in real Chromium (390px coarse touch, isolated
backend) on base 5728df047: Back from the project-plan editor,
the notebook note detail and the Learnings supersede form each
switched tab to Chat and left the dirty form open unseen; the
supersede Cancel also discarded typed words with no question,
and opening another note/notebook replaced unsaved note words
silently. The note detail had no close affordance at all.

After the fix, verified at 390px (17 checks), 320px and desktop
1280 (judge pass): clean Back closes only the editor with focus
on the opener; dirty Back asks, keep-editing keeps words and
re-arms, discard closes; Back while the discard question is
open closes only the question; next Back returns to Chat with
the draft kept; Close note is 44px at phone widths; no
horizontal overflow at 390/320; reduced motion collapses
transitions; no page errors. Audited clean, unchanged: label-
wrapped checkboxes in Projects (small input, full label target),
contrast/reduced-motion from the Round W audit. The edited
modules are lazy, so first load is unchanged.

Unchecked, honestly: rename/rewrite-apply in flight is not
Back-guarded (only note save is); live provider/mailbox/media/
mic legs, Windows and the owner's phone retest remain owed.
"""
from __future__ import annotations

import gzip
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"
_KN = "js/features/knowledge/"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_project_plan_back_is_cancel():
    src = _read(_KN + "project_plan.js")
    assert "import { popOverlayHistory, pushOverlayHistory }" in src
    # Armed on show, disarmed on every close (save/delete/cancel/
    # project switch all funnel through closeEditor).
    assert "pushOverlayHistory(backClose);" in src
    assert src.count("popOverlayHistory(backClose);") == 1
    assert "if (form.hidden || !form.offsetParent) { history.back(); return; }" in src
    # Dirty Back/Cancel share one question with the newer-words
    # guard; busy/loading refuses and re-arms.
    assert "async function cancelEditor(closer)" in src
    assert "Your newer words were kept" in src
    assert "if (busy || loading) { if (closer) pushOverlayHistory(closer); return; }" in src
    assert "part('cancel').addEventListener('click', () => void cancelEditor(null));" in src
    # Focus returns to the opener for the item kind.
    assert "(kind === 'milestone' ? addMilestone : addTask).focus();" in src


def test_notebook_note_back_is_close_note():
    src = _read(_KN + "notebooks.js")
    assert "import { popOverlayHistory, pushOverlayHistory }" in src
    assert "const noteBack = new WeakMap();" in src
    assert "armNoteBack(box, (closer) => cancelNote(closer)).dirty = noteDirty;" in src
    # Navigated-away note lets Back continue; manual close,
    # notebook switch and note delete all disarm (no dead Back).
    assert "if (!box.isConnected || !box.firstElementChild || !box.offsetParent)" in src
    assert src.count("disarmNoteBack(") == 4  # definition + 3 callers
    # A visible Close note twin exists and shares the dirty ask.
    assert 'id="nbCloseNoteBtn">Close note</button>' in src
    assert "el(box, 'nbCloseNoteBtn').addEventListener('click', () => void cancelNote(null));" in src
    assert "Your newer words were kept" in src
    # Any note write in flight refuses Back and re-arms (RY-A
    # widened this from note save to rename/rewrite-apply too).
    assert "if (noteBusy > 0) {" in src
    # Switching note or notebook asks before replacing dirty words.
    assert src.count("noteDetailDirty(") == 3  # definition + 2 guards
    # Focus returns to the note's View button.
    assert "`[data-nb-note-view=\"${CSS.escape(noteId)}\"]`" in src


def test_learnings_supersede_back_is_cancel_and_cancel_asks():
    src = _read(_KN + "learnings.js")
    assert "import { popOverlayHistory, pushOverlayHistory }" in src
    assert "pushOverlayHistory(backClose);" in src
    assert "if (!form.isConnected || !form.offsetParent) { history.back(); return; }" in src
    # Dirty Cancel/Back ask instead of silently discarding.
    assert "async function cancelForm(closer)" in src
    assert "Discard your replacement words?" in src
    assert "Your newer words were kept" in src
    # Save in flight refuses; success disarms before the refresh.
    assert "if (form.querySelector('[type=\"submit\"]').disabled)" in src
    assert src.count("popOverlayHistory(backClose);") == 2
    # Focus returns to the Supersede opener.
    assert "button.focus();" in src


def test_first_load_unchanged_within_budget():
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
    # The fixed editors are lazy: no first-load cost.
    names = {p.name for p in seen}
    assert not {"project_plan.js", "notebooks.js", "learnings.js"} & names
    files = list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css",
        "js/vendor/marked.min.js", "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                for p in files)
    assert total == 421300, total  # Web layout and buttons, budget 455000
    assert 455_000 - total >= 600  # 626 B headroom; budget unchanged

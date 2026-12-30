"""P37-UI30 round-30 pins: remaining Create surfaces tell the truth.

Surfaces: Documents editor + Create hub shell (create/hub.js), Motion
studio (create/motion.js), change review (create/revision_diff.js) —
the Create surfaces rounds 28-29 did not carry (canvas editors, then
Design/Writing/Data). Classes: typed words overwritten by a template
pick or lost to a re-render, confirmation carried to words typed
while the dialog was open, duplicate create/render/send, a render
result presented as the current scene after edits, poll failure as a
dead end, silent step drops, stale print/export, focus dropped.
Behaviour is proven by the Chromium probe in the batch record; these
pins stop regression. All three modules are lazy, so first-load holds.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_documents_confirmations_and_duplicates():
    s = _read("js/features/create/hub.js")
    # Double-clicking New blank / a template created two documents.
    assert "creatingArtifact" in s
    # A template whose content is fetched failed as an unhandled
    # rejection with no words and no retry.
    assert "Could not load that template" in s
    # Discard/delete/restore confirmations carried to words typed
    # while the dialog was open.
    assert "changed while you were deciding" in s
    # Delete could race an in-flight save and double-fire.
    assert "deletingArtifact" in s
    # Export formats could run side by side; an export of earlier
    # words was announced as the current document.
    assert "exportingArtifact" in s
    assert "earlier words" in s
    # Render check / reproduce judge the saved version, but said
    # nothing when unsaved words differed.
    assert "unsaved words were not checked" in s
    # Create and Media now use the same retry handling as every workspace.
    tabs = _read("js/features/tabs/tabs.js")
    assert "retry.textContent = `Retry ${tab.title}`" in tabs
    retry = tabs.split("retry.addEventListener('click'", 1)[1].split("container.replaceChildren", 1)[0]
    assert "void renderTool()" in retry
    assert "container.removeAttribute('aria-busy')" in tabs
    # Print used the saved title and a possibly stale preview.
    assert "ceTitle" in s and "printTitle" in s


def test_motion_template_steps_render_and_send():
    s = _read("js/features/create/motion.js")
    # Picking a template silently replaced typed title/code/steps;
    # picking Blank showed blank while the typed scene stayed.
    assert "Replace the scene you typed?" in s
    assert "changed while you were deciding" in s
    # Removing/adding a step re-rendered from stale data and lost
    # typed step titles; empty-title steps vanished silently.
    assert "readStepsRaw" in s
    assert "Give this step a title" in s
    # Render re-enabled while polling, so a second render raced the
    # first; the result was presented as the current scene.
    assert "renderActive" in s
    assert "earlier scene" in s
    # One poll failure stopped checking forever, with jargon.
    assert "data-motion-poll-retry" in s
    assert "Polling failed" not in s
    # Send-to-chat re-enabled after success (duplicate chats) and a
    # retry after a partial failure created a second chat.
    assert "sentChatId" in s
    assert "Sent to chat" in s
    # Engine/template load failures had no retry in place.
    assert "data-motion-load-retry" in s


def test_change_review_keeps_decisions_and_labels_stale():
    s = _read("js/features/create/revision_diff.js")
    # A failed reload wiped the changes and every Keep/Undo decision
    # (fake empty); switching versions and back reset decisions.
    assert "decisionsByVersion" in s
    assert "data-review-retry" in s
    # Decisions changed while the reviewed text was being prepared
    # were silently not the ones applied.
    assert "changed while" in s
    # The in-panel Close left the toolbar button claiming expanded
    # and dropped focus to the page body.
    assert "onClose" in s

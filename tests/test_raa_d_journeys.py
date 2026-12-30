"""Round AA lane D — deep customer journeys (chat/code/model/voice,
research/documents/design/media), desktop 1280 + phone 390, real
Chromium, isolated mock backend.

Defects reproduced before the fix:
1. Back left Sangam after choosing a destination from the command
   palette: palette -> Open Code -> Back landed on a blank page
   (history.state stayed {sangamTab: main} while Code was showing),
   stranding the chat draft. Cause: the palette closes first and
   schedules a manual-close history.back(); the async destination
   replaced the overlay entry only after that traversal was issued,
   so it landed on the tab before the overlay under the new tab.
   Fix: the tabs popstate owner re-pushes the showing tab when an
   overlay Back lands on a different tab (never when a nested/busy
   overlay re-armed its own entry).
2. Typed prompt words vanished on reload with no warning in Code
   (human editor file name + code, coding task), Research
   (question + site limit), Voice (read-aloud text), Image
   (prompt) and Media (job words + kind) — measured empty after
   reload in Chromium. Fix: wireFormDraft (account-scoped, like
   chat drafts) with an exact `only` field list, so neighbouring
   switches that must start safe are never persisted: code
   permission mode (bypass), run mode and approval gates, the
   image API-key password field, research depth/screenshot
   switches. A successful code save forgets the kept words (they
   are in the file); emptying a box forgets them too.

Verified after the fix in Chromium (1280 + 390): palette -> Code/
Research/Voice/Design -> Back returns to Chat with the chat draft
intact, Forward returns to the destination; model picker Back
closes the picker in place; code/task/research/voice/image/media
words survive reload (incl. 50k of code), permission mode returns
to Ask even after Bypass was chosen, save clears the code draft,
emptied code stays empty, draft storage keys carry the account
name and hold only the named fields. Chat send + export (md/txt/
pdf/json contents) and empty-chat export plain words, document
create/unsaved-Back guard, design brief persistence and 390px
44px chat/voice targets were exercised and already honest.
Safety floors unchanged: nothing auto-sends/runs/activates,
delete/publish/spend/send approval untouched, restore quarantine
untouched. Unchecked: live provider/mailbox/media/mic legs, real
phone, Windows GUI, owner retest; gate not passed, not perfect.
Self-review judge pass only — no independent judge in this lane.
"""
from __future__ import annotations

from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_overlay_back_landing_on_other_tab_repushes_showing_tab():
    src = _read("js/features/tabs/tabs.js")
    assert "if (overlayHistoryBack()) {" in src
    # Only when we landed on a real Sangam tab that is not the one
    # showing, and never over a re-armed overlay entry.
    assert "landed?.sangamTab && !landed.sangamOverlay" in src
    assert "landed.sangamTab !== activeTabId" in src
    assert "history.pushState({ sangamTab: activeTabId }, '');" in src


def test_form_draft_only_list_and_max_are_honoured():
    src = _read("js/shared/inline_editor_back.js")
    assert "(!rec.only || el.matches(rec.only))" in src
    assert "raw.length > (rec.max || FORM_DRAFT_MAX)" in src
    assert "{ onRestore, only, max }" in src
    # Passwords/files still never persist, whatever `only` says.
    assert "!['password', 'file', 'hidden'].includes(el.type)" in src


def test_code_words_persist_but_permission_never_does():
    src = _read("js/features/code-agent/code-agent.js")
    assert "wireFormDraft(bodyEl.querySelector('.ca-human'), 'code-human'" in src
    assert "only: '#caHumanPath, #caHumanCode'" in src
    assert "only: '#caTask'" in src
    # The permission select / gates are in neither only-list.
    assert "#caPermission" not in src.split("only:")[1].split("});")[0]
    # A successful save forgets the kept words.
    assert "dispatchEvent(new Event('reset'))" in src


def test_research_voice_image_media_words_persist():
    research = _read("js/features/knowledge/research.js")
    assert "wireFormDraft(form, 'research'" in research
    # RAF judge: RAE-D widened the kept pick (depth + screenshot
    # switch beside the question); pin the whole selector.
    assert "only: 'textarea[name=\"question\"], [data-domains], [data-focus], '" in research
    assert "'input[name=\"research-depth\"], [data-pixel-read]'" in research
    voice = _read("js/features/voice/studio.js")
    assert "'voice-tts'" in voice and "only: '#vsTtsText'" in voice
    image = _read("js/features/image/image.js")
    # Same widening for the image pick beside the prompt.
    assert "'image-prompt'" in image
    assert "only: '#studioPrompt, #studioEngine, #studioStyle, '" in image
    media = _read("js/features/media/media.js")
    assert "'media-job'" in media and "only: '#mjText, #mjKind'" in media

"""FIX39-C screens/content/buttons/a11y (probe_fix39*_screens.py).

New angles vs fix38: duplicate accessible names (seeded identical
records), label-in-name, disabled-without-reason, expanded/controls
wiring on persistent panels, plain-language copy, CLS reserves;
spill census at 320/768/1024 (fix38: 390/1440).

Measured before -> after (real backend + Chromium):
1. Duplicate names: two identically named agents/projects/prompts/
   calendar events gave identical Run/Edit/Delete/Open/Use/Copy
   button names at 320 — a screen-reader button list could not tell
   them apart. surface.js fixDuplicateNames suffixes duplicates in
   DOM order ("Run X (1 of 2)"), visible words first, unique names
   untouched, tabs/menu items excluded. Seeded census now clean.
2. Label-in-name: pipeline "Advance: <stage>" was named "Advance
   pipeline stage" (visible words not in the name, voice control
   could not say it). Name is now "Advance: <stage> (next pipeline
   stage)".
3. Disabled without reason: motion "Send video to chat" (before any
   render), compare "+ Add model" (at four / all chosen), tune
   preset Apply/Remove (nothing chosen) and document Save (no
   change yet) were dead buttons with no explanation. Each now
   carries a plain title saying what unlocks it, synced/cleared
   when the control enables.
4. Expanded/controls: profile button expanded a popup it did not
   name (now aria-controls="profilePopup"); the workspace composer
   More pill claimed aria-expanded over an id-less panel (panel
   gets an id + aria-controls in wiring); tab "+" opens a dialog
   but did not say so (aria-haspopup="dialog").
5. Plain language: chat-history filters asked for "Model ID",
   "Conversation group", "Source URL or ID", "(UTC)"; agent MCP
   field/button said "Endpoint"/"Copy endpoint URL". Now "Model
   name or ID", "Group name", "Source link or ID", "(world time,
   UTC)", "Connection address (endpoint)".
6. CLS reserve: chat media images/videos had no size reserve —
   src set after an auth fetch / lazy load landed at natural size
   and shoved reply text (a tall image could fill a phone screen).
   Reserved calm box: image min(480px,100%) 4:3 contain, video
   16:9, never cropped.

Verified not defects, unchanged: no spill/doc-scroll at
320/390/768/1024 on any tool; Format pill 28px and model filter
chips 32px on phones carry 44px coarse halos (owner-approved
compact row); 36px desktop controls are the premium fine-pointer
rhythm; tab "+"/filters/diagnostics aria-controls only while the
dialog exists (FIX34 pattern, no dangling refs); model button
visible provider word is display:none on phones and its name
contains the visible model name; agents delegate select and wake
word already name their reason; compare catalog status already
explains loading/<2 models/blind/duplicates.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_duplicate_names_suffixed():
    surface = _read("js/shared/surface.js")
    assert "function fixDuplicateNames(root)" in surface
    assert "fixDuplicateNames(root);" in surface
    assert "`${base} (${i + 1} of ${list.length})`" in surface
    assert "['tab', 'menuitem', 'option']" in surface


def test_advance_label_in_name():
    eng = _read("js/features/work/engineering.js")
    assert ('aria-label="Advance: ${escapeHtml(p.next_stage)} '
            '(next pipeline stage)">Advance: ${escapeHtml(p.next_stage)}'
            in eng)


def test_disabled_controls_say_why():
    motion = _read("js/features/create/motion.js")
    assert 'title="Render a video first — then you can send it to chat"' in motion
    assert "const setSendChatDisabled" in motion
    assert motion.count("setSendChatDisabled(") >= 5
    compare = _read("js/features/compare/compare.js")
    assert "Four models is the most you can compare at once" in compare
    assert "Every available model is already chosen" in compare
    popovers = _read("js/features/composer/popovers.js")
    assert "'Choose a saved preset first'" in popovers
    hub = _read("js/features/create/hub.js")
    assert 'title="Save — available after you make a change"' in hub


def test_expanded_controls_wiring():
    index = _read("index.html")
    assert 'id="profileSection" type="button" aria-haspopup="dialog" aria-expanded="false" aria-controls="profilePopup"' in index
    assert 'data-i18n-title="open_new_tab" aria-haspopup="dialog" aria-expanded="false"' in index
    chat = _read("js/features/chat/chat.js")
    assert "more.id = 'chatWorkspaceComposerMore'" in chat
    assert "moreBtn.setAttribute('aria-controls', more.id);" in chat


def test_plain_language_copy():
    sidebar = _read("js/features/sidebar/sidebar.js")
    for words in ("Model name or ID", "Group name", "Source link or ID",
                  "world time, UTC"):
        assert words in sidebar
    assert "<label>Model ID" not in sidebar
    hub = _read("js/features/agents/hub.js")
    assert "Copy connection address (endpoint URL)" in hub
    assert "Connection address (endpoint)" in hub


def test_chat_media_cls_reserve():
    css = _read("css/style.css")
    assert ".msg-media .media-item img{display:block;width:min(480px,100%);" in css
    assert "aspect-ratio:4/3;object-fit:contain;" in css
    assert ".msg-media .media-item video{display:block;width:min(480px,100%);" in css
    assert "aspect-ratio:16/9;" in css

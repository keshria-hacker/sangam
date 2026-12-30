"""FIX30-D pins: non-chat screens UI/UX/a11y/content measured defects.

Probe: tests/e2e/probe_fix30_screens.py (real backend + Chromium,
internal only). New angles vs fix29: dark/oled/high-contrast and
blue/teal/amber accent contrast incl. placeholder + input-border
non-text contrast on all 30 tab tools, welcome/login in every theme,
every settings category in dark, 44px target census at 1440 + 390
(touch), WCAG 1.4.12 text-spacing, jargon census, keyboard journeys
(welcome/login/sidebar/tabs/profile/search/tab-context/settings/
documents/automations/media), seeded sidebar chats, agent builder
and automation builder states. Scratch /dev/shm/s30d.

Measured before -> after:
- Sidebar search was a keyboard dead end: ArrowDown in Search chats
  did nothing and Escape left the filter in place (focus stayed in
  the input, list stayed filtered). Now ArrowDown steps into the
  first result row (roving history list takes over) and Escape
  clears the search, restoring the full list with focus kept.
  Verified seeded: "Spring" -> 1 row, ArrowDown focuses
  "Open chat: Spring fair plan", Escape -> value '', 2 rows.
- Touch targets: checkbox/radio label rows measured 32px and
  sliders 32px on coarse pointers; the settings-search clear
  button was 28x28 desktop and 28 wide on phones. Coarse rows and
  sliders now take 44px, clear button 36x36 desktop / 40x44 touch
  (search input padding widened so text never slides under it).
  Verified: agent/automation check rows 40 desktop -> 44 touch.
- Plain words in Agents: tool pickers and agent cards showed raw
  snake_case (web_search, run_bash...), the 4-step builder review
  showed the raw policy enum (always_ask), "tool call" / "system
  prompt" / "bound procedures" / "Prompt IDE" / "dry-run" faced
  the user. Now plain labels everywhere (Search the web, Run
  commands, Ask before every action, Instructions for this agent,
  Skills, Prompt studio); stored values unchanged.
- Plain words in Automations/Settings: "Custom (cron)" and
  "Schedule code (cron)" -> schedule code; backup hints no longer
  say "Snapshots the database and vector index, then proves the
  restore" (x3 surfaces) or "digest of monitored updates".

Clean as measured, unchanged: contrast in dark/oled/high-contrast
and blue/teal/amber accents on all 30 tools + welcome/login +
every settings category + profile/documents-editor/automation-
builder/media (only poster document-content text over its sibling
band, a probe false positive); placeholder and input-border
contrast; text-spacing (clamps are the Show-more rest state);
welcome/login keyboard (focus to username, wrong-password alert
wired with aria-invalid + describedby); profile menu and tab
context menu arrows + Escape focus return; tab picker Escape
returns to the + button; settings search Escape clears; jargon
left only in developer-depth surfaces (Reference/Extensions/
calendar tools, plain label first).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
SURF = (FE / "css/surfaces.css").read_text(encoding="utf-8")


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_sidebar_search_arrow_down_and_escape():
    js = _read("js/features/sidebar/sidebar.js")
    assert "FIX30-D: ArrowDown steps from the search box" in js
    assert "syncHistoryTabStops(elements.chatHistory, first.dataset.chatId)" in js
    # P51B111-C: Escape is IME-guarded and clears through the one
    # path that re-runs any remaining filter/archived search.
    assert "event.key === 'Escape' && !event.isComposing" in js
    assert "clearSearchQuery();" in js
    assert "renderChatHistory('');" in js


def test_touch_targets_44_on_coarse_pointers():
    assert "@media (pointer:coarse){" in SURF
    assert '.tool-tab-body label:has(> input[type="checkbox"])' in SURF
    assert ".tool-tab-body .approval-option{min-height:44px;}" in SURF
    assert '.tool-tab-body input[type="range"]{min-height:44px;}' in SURF
    assert ".sp-search-clear{width:40px;height:44px;right:2px;}" in SURF
    # desktop clear button 40px (P51B95-C raised 36 -> 40), padding clears it
    assert "width:40px;height:40px;border:none;background:transparent" in SURF
    assert ".sp-search input{padding-right:var(--space-24);}" in SURF


def test_agent_tools_and_policy_plain_words():
    js = _read("js/features/agents/hub.js")
    assert "web_search: 'Search the web'" in js
    assert "run_bash: 'Run commands'" in js
    assert "always_ask: 'Ask before every action'" in js
    assert "escapeHtml(toolLabel(t))" in js
    assert "POLICY_LABELS[state.policy]" in js
    assert "Instructions for this agent" in js
    tools = _read("js/features/tabs/features.js")
    assert "id: 'work.prompts', dest: 'work', title: 'Prompt studio'" in tools
    for jargon in ("every tool call", "tool calling'", "no tool calling", "system prompt below", "bound procedures",
                   "Prompt IDE',", "dry-run preview", "escapeHtml(state.policy)"):
        assert jargon not in js, jargon
    # stored values unchanged
    assert "data-b-tool=\"${escapeHtml(t)}\"" in js
    assert 'value="${t}"' in js


def test_automation_and_backup_plain_words():
    auto = _read("js/features/automations/ui.js")
    assert ">Custom schedule code</option>" in auto
    assert "cron" not in auto.split("autoCronWrap")[1].split("</label>")[0] \
        .replace('name="cron"', "")
    assert "vector index" not in auto
    assert "digest of monitored updates" not in auto
    sections = _read("js/features/settings/sections.js")
    page = _read("js/features/settings/settings_page.js")
    assert "vector index" not in sections
    assert "vector index" not in page
    assert "Save a copy of your data" in sections

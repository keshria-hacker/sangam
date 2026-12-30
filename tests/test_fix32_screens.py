"""FIX32-D pins: non-chat screens UI/UX/a11y/content measured defects.

Probe: tests/e2e/probe_fix32_screens.py (real backend + Chromium,
internal only). New angles vs fix31: welcome/login pre-auth at
320/390/768/1440, disabled-without-reason census, vague bare-verb
buttons, target sizes (40 desktop / 44 touch), settings categories
(19) + Agents inner tabs (Tasks/Teams/Compare/Prompt studio/Agent
runs/Approvals) + calendar views, picker/palette/profile chrome,
dark-scheme and WCAG text-spacing checks.

Measured before -> after:
- Agents inner views spilled on phones: Teams monitor table to
  R699 at 390px, Compare/Prompt-studio model pickers to R467 at
  390px and 320px (select sized by its longest option, flex picker
  could not shrink). Pickers shrink/wrap with the 220px cap
  restored; monitor table is fixed-layout, its model select caps
  at the cell, and Tokens/Context columns drop below 761px.
- Disabled without a linked reason: Tab bar strength slider,
  Import roster, Prompt-studio Run/Add model, Add task (no
  project), Create widget (no chat key). Each now points
  aria-describedby at the visible reason/status line.
- Tab-picker search input 32px and palette search 36/32px tall;
  now 40px desktop / 44px coarse pointers, and the picker input
  gained the palette's enterkeyhint/autocapitalize/spellcheck.
- Plain words: focus-timer "Start/Pause/Resume" -> "... timer";
  motion step Remove names its step, "t (s)" -> "Seconds";
  30 lazy "(s)" counts in Activity/DevQA/eval suites -> plural();
  eval suite "mode ultra" -> "improvement ultra (strictest)";
  widget setup "chat-scoped API token / origins / msgs" ->
  "chat-only key / websites allowed / messages"; photo shrinker
  "Max width px" -> "Widest (pixels)".

Clean as measured, unchanged: welcome + login at every width
(labels, autocomplete, 48px fields, wrong-password alert with
aria-invalid/describedby and focus to password); all 30 tools at
1440/390 had no sub-40/44px targets, no spill, no low contrast
(poster canvas art text excepted — artwork, not UI); settings
categories 40/44px; tab-close 28px box carries a ::after hit
area to 40px (44px coarse); required fields already announce
"(required)" via surface.js; Agents delegate select already says
"Create an agent first (above)".
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
SURF = (FE / "css/surfaces.css").read_text(encoding="utf-8")
STYLE = (FE / "css/style.css").read_text(encoding="utf-8")


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_agents_inner_views_no_phone_spill():
    assert ".cmp-model-picker{min-width:0;max-width:100%;}" in SURF
    assert ".cmp-model-picker select{min-width:0;flex:1 1 auto;width:100%;max-width:min(220px,100%);}" in SURF
    assert ".tm-monitor-table{table-layout:fixed;}" in SURF
    assert ".tm-monitor-table select{width:100%;min-width:0;max-width:100%;}" in SURF
    assert ".tm-monitor-table th:nth-child(3),.tm-monitor-table td:nth-child(3)," in SURF


def test_disabled_controls_name_their_reason():
    theme = _read("js/features/settings/theme_tokens.js")
    assert 'aria-describedby="studio-tabbar-strength-hint"' in theme
    assert 'id="studio-tabbar-strength-hint"' in theme
    teams = _read("js/features/teams/teams.js")
    assert 'disabled aria-describedby="teamRosterPreview">Import roster' in teams
    assert "Import turns on after that" in teams
    pi = _read("js/features/work/prompt-ide.js")
    assert 'id="piRun" type="button" disabled aria-describedby="piCatalogStatus"' in pi
    assert 'id="piAddModel" type="button" disabled aria-describedby="piCatalogStatus"' in pi
    hub = _read("js/features/agents/hub.js")
    assert 'aria-describedby="hubTaskStatus">Add task' in hub
    assert 'id="hubTaskStatus" data-task-status' in hub
    dist = _read("js/features/settings/distribution.js")
    assert 'disabled aria-describedby="embCreateHint"' in dist
    assert 'id="embCreateHint">Create widget turns on after you make a chat-only key in Security.' in dist


def test_search_inputs_meet_target_size():
    picker = SURF.split(".tab-picker-search input{flex:1;", 1)[1].split("}", 1)[0]
    assert "min-height:40px;" in picker
    assert ("@media (pointer:coarse),(max-width:640px){\n"
            "  .tab-picker-search input,.palette-input-wrap input{min-height:44px; "
            "font-size:var(--text-input-mobile);}") in SURF
    assert ".palette-input-wrap input{\n  flex:1; min-width:0; background:transparent; border:none; outline:none; font-size:var(--text-base); color:var(--text-primary); min-height:40px;\n}" in SURF
    # P51B124-G: selector strengthened in P51B112-C to beat
    # .btn-sm 36px; phone width raises it to 44px.
    assert ".palette-modes button.btn-sm{min-height:40px;}" in SURF
    assert ".palette-modes button.btn-sm{min-height:44px;}" in SURF
    tabs = _read("js/features/tabs/tabs.js")
    assert 'data-picker-search-input enterkeyhint="search" autocapitalize="none" spellcheck="false"' in tabs


def test_plain_words():
    life = _read("js/features/calendar/life.js")
    assert "data-ev-focus-start>Start timer</button>" in life
    assert "stopTimer('Pause" not in life
    assert "'Pause timer'" in life and "'Resume timer'" in life
    assert 'placeholder="Widest (pixels)"' in life
    motion = _read("js/features/create/motion.js")
    assert 'aria-label="Remove step ${i + 1}"' in motion
    assert 'placeholder="Seconds"' in motion
    for rel in ("js/features/runs/runs.js", "js/features/runs/evalsuites.js",
                "js/features/work/devqa.js"):
        src = _read(rel)
        for stale in ("finding(s)", "case(s)", "file(s)", "time(s)",
                      "worker(s)", "result(s)", "chat(s)", "chain(s)"):
            assert stale not in src, (rel, stale)
    ev = _read("js/features/runs/evalsuites.js")
    assert "improvement ${escapeHtml(" in ev
    assert "ultra:'ultra (strictest)'" in ev
    dist = _read("js/features/settings/distribution.js")
    assert "Create a chat-scoped" not in dist and "Bound to a chat-scoped" not in dist
    assert "Websites allowed" in dist
    assert "} msgs" not in dist

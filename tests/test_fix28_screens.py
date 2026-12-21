"""FIX28-C pins: screens/content/buttons/a11y measured defects.

Probe: tests/e2e/probe_fix28_screens.py (all 30 tab tools at
1440, welcome/login/failed-login, picker/profile keyboard,
phone 390 subset, reduced-motion, WCAG 1.4.12 text spacing).
Measured before -> after:
- Disclosure summaries were the last sub-40 desktop targets
  (tool-body 36, .sg-disclosure 32) beside 40px buttons; toast
  close 32 desktop (outside tool body) -> all 40, coarse 44.
- Card text line-clamped to 3 lines clipped under text spacing
  (scrollHeight 176-215 vs clientHeight 59 on Reference/Agents)
  and silently cut descriptions at rest -> full text, no clip.
- Reference kind segments still read "MCP servers"/"Patterns"
  while chips said Tool server/AI pattern -> segments match.
- Extension names "Skill pack:agent loop" (hyphenated registry
  prefix survived plainExtensionName) -> "Agent loop".
- "Add routine (disabled)" read as a disabled button; it means
  the routine starts switched off -> "Add routine" + hint, and
  the pinned aria-label from test_p15 is restored.
- Saved outputs had no heading at all; Skills' first heading
  was ~1,376px down -> sr-only h3 each, like Projects/Research.
- Multi-step media title raced the Media section label (title
  "Media" desktop, "Multi-step media" phone) -> mode names the
  screen, including returning to Media with pipeline showing.
- Quality & checks: PoC/CVSS/OWASP/brain-init/dupcheck jargon
  in plain hints and 8 disabled buttons with no reason ->
  proof-checked plain words; every greyed button titles why
  and clears it when it works (incl. catalogue Refresh).
Clean as measured, unchanged: welcome/login (inert shell,
failed login aria-invalid + describedby + focus), picker and
profile keyboard (arrows/Escape/focus return), reduced motion
(0 running animations), phone subset overflow 0, segmented
2px gap and subnav 4px gap are the deliberate systems,
Knowledge search/export header above its tabs is deliberate.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SURF = (ROOT / "mainfiles/frontend/css/surfaces.css").read_text(
    encoding="utf-8")
LIB = (ROOT / "mainfiles/frontend/js/features/library/library.js"
       ).read_text(encoding="utf-8")
FEAT = (ROOT / "mainfiles/frontend/js/features/tabs/features.js"
        ).read_text(encoding="utf-8")
AGENTS = (ROOT / "mainfiles/frontend/js/features/agents/hub.js"
          ).read_text(encoding="utf-8")
RUNS = (ROOT / "mainfiles/frontend/js/features/runs/runs.js"
        ).read_text(encoding="utf-8")
HUB = (ROOT / "mainfiles/frontend/js/features/create/hub.js"
       ).read_text(encoding="utf-8")
DEVQA = (ROOT / "mainfiles/frontend/js/features/work/devqa.js"
         ).read_text(encoding="utf-8")
CATALOG = (ROOT / "mainfiles/frontend/js/features/models/catalog.js"
           ).read_text(encoding="utf-8")


def test_summary_and_toast_targets_join_40_system():
    assert ".tool-tab-body summary,.sg-disclosure > summary" in SURF
    assert ".sheet-more-tools > summary{min-height:40px;}" in SURF
    assert ".toast-close{width:40px;height:40px;}" in SURF


def test_card_text_not_clamped():
    assert "-webkit-line-clamp:unset" in SURF
    assert ".tool-tab-body .sg-card-text" in SURF


def test_reference_segments_plain_and_match_chips():
    # FIX33-C: segments gained "Catalogue kind:" aria-labels so the
    # Tool servers filter no longer shares the Library tab's name.
    assert 'data-ref-kind="mcp_server" aria-pressed="false" aria-label="Catalogue kind: Tool servers">Tool servers<' in LIB
    assert 'data-ref-kind="llm_pattern" aria-pressed="false" aria-label="Catalogue kind: AI patterns">AI patterns<' in LIB
    assert ">MCP servers</button>" not in LIB
    cat = (ROOT / "mainfiles/frontend/js/features/tabs/features_catalogue.js").read_text(encoding="utf-8")  # P51B89-C: split out
    assert "Reference entries for tool servers and AI patterns." in cat


def test_extension_plain_name_strips_hyphenated_pack_prefix():
    assert "skill[-_ ]pack" in LIB
    assert "[a-z][a-z_-]*" in LIB


def test_routine_wording_not_a_disabled_button():
    assert 'aria-label="Add routine: ${escapeHtml(t.name)} (starts disabled)"' in AGENTS
    assert "Add routine (disabled)" not in AGENTS
    assert "Starts switched off — you turn it on." in AGENTS


def test_saved_outputs_and_skills_have_headings():
    assert '<h3 class="sr-only">Saved outputs</h3>' in RUNS
    assert '<h3 class="sr-only">Skills</h3>' in LIB
    assert "until you click Install" not in LIB


def test_media_mode_names_the_screen():
    assert "label: 'Multi-step media'" in HUB
    assert "label: 'Media'" in HUB
    assert '[data-media-mode="pipeline"][aria-pressed="true"]' in HUB


def test_devqa_plain_words_and_disabled_reasons():
    for jargon in ("Run PoC-validated review", "PoC review failed",
                   "Run batch triage", "Render report"):
        assert jargon not in DEVQA, jargon
    assert "Run proof-checked review" in DEVQA
    assert "stageLabel(huntCurrent)" in DEVQA
    assert "'brain-init': 'preparing'" in DEVQA
    assert "const why = (btn, reason)" in DEVQA
    for reason in ("Paste code above first", "Paste text above first",
                   "Start a campaign first",
                   "Give the service a name and address first"):
        assert reason in DEVQA, reason
    assert "refresh.title = 'Refreshing models…'" in CATALOG
    assert "refresh.title = ''" in CATALOG

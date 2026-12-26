"""BB-TABS white-box pins (2026-12-15 verification batch).

Each pin covers a defect found by walking all 29 feature tabs + the 12
Settings categories in a real browser (fresh and data-filled, desktop
1280 and mobile 375). Pins read shipped source / call the validator
directly; the browser behaviour itself is proven by the BB-TABS probe
recorded in the batch report.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "mainfiles" / "frontend" / "js"


def _read(rel):
    return (JS / rel).read_text(encoding="utf-8")


def test_code_open_missing_file_speaks_plainly():
    # BB-TABS D1: fresh workspace, default name hello.py, Open file ->
    # "Could not open: not a file: hello.py" (backend jargon, no next
    # step). The missing-file case now names the file and the way out.
    code = _read("features/code-agent/code-agent.js")
    assert "No file named ${wanted || 'that'} yet" in code
    assert "press Save file to create it" in code
    assert "/^not a file:/.test(err.message)" in code


def test_theme_presets_tell_the_truth_about_the_default():
    # BB-TABS D2: Appearance called Sangam Dark "the everyday default"
    # while Paper Light was the current/default preset — contradicting
    # the paper-default design law on the very screen that sets it.
    tokens = _read("features/settings/theme_tokens.js")
    assert "the everyday default" not in tokens
    assert "Warm paper — the Sangam default, matching the chalk artwork." in tokens
    assert "Paper (default)" in tokens
    schema = _read("shared/settings_schema.js")
    assert "Paper (light) matches the hand-drawn chalk artwork and is the default" in schema


def test_automation_trigger_error_matches_the_validator():
    # BB-TABS D3: weekly@09:00 was rejected with a message claiming
    # @HH:MM is optional for weekly too. Only day triggers take a time.
    import sys
    sys.path.insert(0, str(ROOT / "mainfiles"))
    from backend.automations import validate_automation

    assert validate_automation("weekly", "backup") is None
    assert validate_automation("daily@08:00", "briefing") is None
    err = validate_automation("weekly@09:00", "backup")
    assert err is not None
    # Plain words, never echoing the typed schedule back.
    assert err == (
        'That schedule is not understood. Write it plainly, '
        'like "daily 7am", "every Monday at 9", '
        '"monthly 1st 9:00" or "every 2 hours".')
    assert "weekly@09:00" not in err
    err2 = validate_automation(["weekly"], "backup")
    assert err2 is not None and err2.startswith(
        "Write the schedule and the action as text.")


def test_tab_strip_stays_slim_with_destination_tabs_open():
    # BB-TABS D4: strip measured 43px with Chat alone, 46px after any
    # destination tab opened — the 28px comfort-floor close button plus
    # space-3 vertical tab padding made destination tabs 41px tall.
    css = (ROOT / "mainfiles" / "frontend" / "css" / "style.css").read_text(encoding="utf-8")
    tab_rule = css[css.index("\n.tab{\n"):css.index(".tab span{")]
    # PPT lane: inline padding space-5 -> space-4 (many tabs shrink).
    assert "padding:var(--space-1) var(--space-4)" in tab_rule
    assert "min-height:32px" in tab_rule
    # Close button is 24px now (28px pin was stale at HEAD;
    # refine B verified), hit overlay kept via ::after inset.
    assert ".tab .tab-close{width:24px; height:24px;}" in css

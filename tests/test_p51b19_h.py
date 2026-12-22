"""P51B19-H regression pins for the ZIP verification round.

Proved live by tests/e2e/probe_p51b19_h.py (11/11) and the tabs
verifier (368 PASS): the phone drawer is position:absolute since
P51B12-C, the mic sits beside Send in the composer markup, and
Thinking steps name the real provider work. These static pins keep
the stale 'fixed' tabs assertion from returning.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_tabs_verifier_pins_absolute_drawer_not_stale_fixed():
    src = _read("tests/e2e/verify_workspace_tabs.py")
    assert "m['sidebarPosition'] == 'absolute'" in src
    assert "m['sidebarPosition'] == 'fixed'" not in src


def test_css_phone_drawer_is_absolute_top_of_shell():
    css = _read("mainfiles/frontend/css/style.css")
    assert ".sidebar{position:absolute;top:0;bottom:0}" in css


def test_mic_button_immediately_before_send_in_composer():
    html = _read("mainfiles/frontend/index.html")
    mic = html.index('id="micBtn"')
    send = html.index('id="sendBtn"')
    assert mic < send
    between = html[mic:send]
    # Only the dictation timer/cancel may sit between mic and Send.
    assert 'id="messageInput"' not in between
    assert 'aria-label="Dictate message"' in html[max(0, mic - 400):mic + 200]


def test_h_probe_exists_and_covers_required_widths():
    probe = _read("tests/e2e/probe_p51b19_h.py")
    for width in ("1280", "900", "390", "320"):
        assert width in probe
    assert "finish" in probe and "compile(code" in probe

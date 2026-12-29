"""RAD judge: independent breaks in the merged B/C/E/F tree.

Reproduced before the fix (Chromium 390px + desktop, own inputs):
- B: Alpha -> Beta -> Settings -> Back landed on Alpha, skipping
  Beta: the chat Back was an overlay-stack entry, and switching
  tabs replaced that history entry while the closer stayed armed.
- B: skipping setup while the key SAVE (not the test) was in
  flight promised "nothing will be saved", then the key saved and
  "Provider connected" overrode the skip; skipping during the
  Ollama check likewise ended in "Ollama ready" + setup-done,
  removing the banner the skip had just shown.
- C: the batch-approval query-data warning was truncated away by
  50 long hosts, and a query on the 51st address was never even
  scanned for the warning.
- C: faß.example canonicalised to fass.example (IDNA2003), so
  robots.txt was fetched from the wrong site and the two distinct
  sites shared a gate/robots cache.
- E: an all-day event ending before it starts on the same local
  date silently became a one-day event.
- F: if appearance.js failed its boot load, a later successful
  load (theme shortcut) never ran initAppearance: the toast said
  "Theme: Dark", the screen stayed light, and the theme button
  stayed dead for the session.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
_JS = _ROOT / "mainfiles/frontend/js"
SIDEBAR = (_JS / "features/sidebar/sidebar.js").read_text(encoding="utf-8")
TABS = (_JS / "features/tabs/tabs.js").read_text(encoding="utf-8")
SETUP = (_JS / "features/setup/setup.js").read_text(encoding="utf-8")
APP = (_JS / "app.js").read_text(encoding="utf-8")


def test_chat_back_is_a_place_not_an_overlay():
    # Chat moves push their own history place naming the chat;
    # tab switches can no longer replace the entry under an armed
    # overlay closer and skip the current chat.
    assert "sangamChat" in SIDEBAR
    assert "armChatBack" not in SIDEBAR
    assert "sangamChat" in TABS
    # Back landing on a chat place reopens that chat (or the
    # new-chat home for a null marker); signed-out never reopens.
    assert "handleChatBack" in SIDEBAR
    assert "if (!getSettingsAccount()) return;" in SIDEBAR


def test_setup_skip_never_promises_what_it_cannot_keep():
    # Phase-aware: skipping mid-test/check saves nothing from the
    # check; skipping mid-save says the save already started.
    assert "setupSkipped" in SETUP
    assert "stepPhase" in SETUP
    assert "already being saved" in SETUP
    # A skipped Ollama check must not mark setup done or remove
    # the banner the skip just showed.
    assert "if (setupSkipped) return;" in SETUP


def test_batch_preview_warning_survives_long_hosts_and_tail():
    from backend.agent_runtime.approval import _destination_preview

    urls = [f"https://{'a' * 60}{i}.{'b' * 60}.example/c?data=x"
            for i in range(50)]
    preview = _destination_preview({"urls": urls})
    assert "extra data" in preview
    assert "data=x" not in preview
    # The 51st address is scanned for the warning too, even
    # though its host is not shown.
    urls = [f"https://h{i}.example/x" for i in range(50)]
    urls.append("https://last.example/c?secret=1")
    preview = _destination_preview({"urls": urls})
    assert "extra data" in preview
    assert "secret=1" not in preview
    assert "1 more address" in preview


def test_idna_deviation_hosts_are_distinct_sites():
    from backend.web_extract import _canonical_host_key
    from backend.web_extract import _canonical_origin

    # ß is not ss under IDNA2008/UTS-46 (browsers resolve
    # xn--fa-hia.example); merging them fetched the wrong
    # site's robots.txt.
    assert _canonical_host_key("https://faß.example/a") == \
        "xn--fa-hia.example"
    assert _canonical_host_key("https://faß.example/a") != \
        _canonical_host_key("https://fass.example/a")
    assert _canonical_origin("https://faß.example/a") == \
        "https://xn--fa-hia.example"
    # The RAD-C unification still holds for ordinary IDNA.
    assert _canonical_host_key("https://münchen.example/a") == \
        _canonical_host_key("https://xn--mnchen-3ya.example/b")


def test_allday_end_before_start_same_date_refuses():
    from backend.calendar_events import CalendarError
    from backend.calendar_events import normalise_event_payload

    with pytest.raises(CalendarError):
        normalise_event_payload({
            "title": "Holiday", "all_day": True,
            "timezone": "Asia/Kolkata",
            "starts_at": "2027-02-10T15:00:00",
            "ends_at": "2027-02-10T09:00:00"})
    # Equal still means one day (the editor's same-date pick).
    out = normalise_event_payload({
        "title": "Holiday", "all_day": True,
        "timezone": "Asia/Kolkata",
        "starts_at": "2027-02-10", "ends_at": "2027-02-10"})
    assert out["ends_at"] > out["starts_at"]


def test_appearance_init_runs_on_first_successful_load():
    # A failed boot load must not leave the theme button and
    # settings sync dead: whichever load first succeeds inits.
    assert "appearanceInited" in APP
    assert "m.initAppearance()" in APP

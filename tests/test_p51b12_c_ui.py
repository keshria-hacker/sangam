"""P51B12-C pins: fixed toast/drawer vs real chrome height.

Geometry proven by tests/e2e/probe_p51b12_c_ui.py (Chromium
1280x900 / 390x844 / 320x700 / 844x390, real backend): before —
toast top was fixed at 60px desktop / 112px phone and the phone
drawer at 52px, assuming default chrome. With an announcement
banner the tab strip bottom moved to 92 (1280) / 157 (390) while
the toast stayed at 60 / 112, covering the tabs; banner+offline
moved it to 129 / 214 / 234 (320). The open drawer top stayed 52
while the shell top was 165 (390 banner+offline), so its close
button (66..110) sat under the phone top bar (53..108) and
Playwright reported the top bar intercepting its clicks. After —
toast sits 17px (desktop) / 8px (phone) below the measured tab
strip bottom in every banner/offline/largest-look combination,
the drawer top equals the shell top, and defaults are exact
(toast 58 / 112, Send right 1156 / 375 / 309, overflow 0,
contrast clean, steady CLS 0, 0 page errors). Also restored
three CSS rule blocks the batch-11 seam comment-shortening had
corrupted (coarse-pointer 44px floors, Home/Library/Night/
Calendar CLS reserves, desktop composer axis media query):
before, B10 probe failed model-menu anchoring (menu left 316 vs
button 394; RTL right 706 vs 886) and B9 failed accessibility
row height ([40, 28]) and phone input floor (12.6px at size
0.9); after, those probes pass again (see record).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
BLOCK = CSS[CSS.index(".toast-container{top:calc(var(--chrome-bottom,43px)"):]
APPEARANCE = (FE / "js" / "features" / "settings"
              / "appearance.js").read_text(encoding="utf-8")


def test_toast_follows_measured_chrome_bottom():
    assert ".toast-container{top:calc(var(--chrome-bottom,43px)" \
        " + 17px)}" in BLOCK
    assert ".toast-container{top:calc(var(--chrome-bottom,104px)" \
        " + 8px)}" in BLOCK
    assert "function syncChromeBottom()" in APPEARANCE
    assert "'--chrome-bottom'" in APPEARANCE
    assert "tab.getBoundingClientRect().bottom" in APPEARANCE


def test_chrome_bottom_updates_without_a_settings_change():
    # Banner dismiss, offline and LAN banners resize the shell;
    # none of them is a settings change, so observe the shell.
    assert "new ResizeObserver(syncChromeBottom)" in APPEARANCE
    assert "'.app-shell,#tabStrip'" in APPEARANCE
    assert "applyAnnouncementBanner();\n  syncChromeBottom();" \
        in APPEARANCE


def test_phone_drawer_anchors_to_shell_not_fixed_offset():
    assert "@media (max-width:900px){" in BLOCK
    assert ".sidebar{position:absolute;top:0;bottom:0}" in BLOCK


def test_seam_corrupted_css_rules_restored():
    # Coarse-pointer touch floors (P40-UI33-MOBILE).
    for rule in (".scroll-bottom-btn{width:44px;height:44px;}",
                 ".toast-close{width:44px;height:44px;",
                 ".chat-item-menu-btn{width:44px;height:44px;}",
                 ".msg-actions button{min-width:44px;min-height:44px;}"):
        assert rule in CSS + (Path(__file__).resolve().parents[1] / "mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8"), rule
    # CLS reserves (FIX2-SCREENS).
    for rule in ("#homeStarts{min-height:15.5rem;}",
                 "#libDiscovery{min-height:21rem;}",
                 "[data-cal-body]{min-height:40rem;}",
                 "#homeStarts{min-height:45rem;}"):
        assert rule in CSS + (Path(__file__).resolve().parents[1] / "mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8"), rule
    # Desktop composer axis (FIX15-CHATBOX).
    assert "@media (min-width:641px){\n  body:not(" \
        "[data-pref-composer-density=\"compact\"])" in CSS
    assert "padding:var(--space-5) var(--space-6) var(--space-5);}" in CSS
    # No truncated-comment debris remains.
    assert "min-height:44/*" not in CSS
    assert "min-heigh/*" not in CSS
    assert "*/lies;" not in CSS

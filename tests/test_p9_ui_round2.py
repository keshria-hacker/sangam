"""P9-UI round-2 pins.

Fresh-eyes audit findings, pinned so they cannot regress silently:
every Font Awesome class the UI names must exist in the vendored
subset (the composer Attach icon was invisible — fa-paperclip is not
in it), the surface layer names unnamed controls and never promotes
a header data-transfer action, one name per thing in the shell copy,
and a comfortable hit-area floor for the controls people touch most.
Behaviour is proven by the Chromium probe in the batch evidence.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
JS = FE / "js"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_every_icon_class_exists_in_vendored_fontawesome():
    # P12-PERF: first load ships the generated subset; every icon the
    # UI names must exist in THAT sheet, not only the full one.
    css = _read("assets/fontawesome/css-subset.min.css")
    have = set(re.findall(r"\.(fa-[a-z0-9-]+):before", css))
    assert have, "vendored Font Awesome css not parsed"
    used = {}
    for path in list(JS.rglob("*.js")) + [FE / "index.html"]:
        if "vendor" in path.parts:
            continue
        for name in re.findall(r"\b(fa-[a-z][a-z0-9-]*)\b", path.read_text(encoding="utf-8")):
            if name in ("fa-solid", "fa-regular", "fa-brands", "fa-spin") or name.endswith("-subset"):  # font preload
                continue
            # P10-UI: fa-align-${align} expands to left/center/right,
            # all in the vendored subset; the regex sees the prefix.
            if name == "fa-align":
                continue
            used.setdefault(name, path.relative_to(FE).as_posix())
    missing = {n: w for n, w in used.items() if n not in have}
    assert not missing, f"invisible icons (not in vendored subset): {missing}"


def test_surface_layer_names_unnamed_controls():
    surface = _read("js/shared/surface.js")
    assert "function fixLabels" in surface
    assert "fixLabels(root)" in surface
    # Names derive from what sighted users see; named controls untouched.
    assert "aria-labelledby" in surface
    assert "placeholder" in surface
    # Header action bars are chrome: Import beside Reset never promotes.
    # P23-UI-COMPACT removed the duplicate title bar (.tool-view-actions
    # gone with it); P24 milestone re-base to the surviving selector.
    assert ".sp-actions, .sp-header" in surface


def test_one_name_per_thing_in_shell_copy():
    index = _read("index.html")
    # Sign in pairs with Sign out (was Sign in / Logout / Log out).
    assert '<span data-i18n="sign_out">Sign out</span>' in index
    assert "> Logout" not in index
    auth = _read("js/features/auth/auth.js")
    assert "title: 'Sign out?'" in auth
    assert "confirmLabel: 'Sign out'" in auth
    # Profile menu entries name their actual destinations.
    assert "Privacy &amp; data" in index
    assert '<span data-i18n="settings">Settings</span>' in index
    assert "Account Settings" not in index
    # The rail is gone; no copy may send users to it.
    for rel in ("index.html", "js/features/tabs/tabs.js"):
        assert "from the rail" not in _read(rel), rel
    # Plain verbs: no Reconcile / Query mode jargon in the shell.
    assert ">Reconcile<" not in index
    assert "Query mode (sources only)" not in index
    assert "My sources only" in index


def test_comfortable_hit_area_floor():
    css = _read("css/style.css")
    block = css.split("P9-UI round 2")[1].split("/* ----------")[0]
    # Pill floor 36 -> 32 in P23-UI-COMPACT (compact composer);
    # coarse-pointer 44px floor below stands. P24 milestone re-base.
    for rule in (".btn-sm{min-height:36px;}",
                 ".icon-btn{width:40px; height:40px;}",
                 ".chat-item-menu-btn{width:32px; height:32px;}",
                 ".pill-control{min-height:32px;}",
                 "@media (pointer:coarse)"):
        assert rule in block, rule
    # Category labels are words, not 10px shouts.
    assert "text-transform:none" in block
    # No AI-slop tells in the new block.
    for tell in ("linear-gradient", "backdrop-filter", "box-shadow:0 0"):
        assert tell not in block, tell


def test_one_thinking_indicator():
    chat = _read("js/features/chat/chat.js")
    # P46-CHAT: ONE expandable Thinking panel — no typing dots beside
    # the label (Abhishek called the old pair a double animation).
    assert "typing-indicator" not in chat
    assert '>thinking<span' not in chat

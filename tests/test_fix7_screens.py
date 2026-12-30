"""FIX7-SCREENS static pins: 360/430/landscape/zoom hunt + request diet.

Behaviour is proven by tests/e2e/probe_fix7_screens.py (Chromium,
all 36 screens at 360/430/844x390/640/1280, typed-word survival,
per-screen request counts). These pins keep the mechanisms in place.
"""
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")


def read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_tab_role_carries_no_expanded_state():
    # aria-expanded is not a tab state; with aria-controls naming the
    # visible panel, screen readers announced the selected tab as
    # "collapsed". Only the open context menu sets it, and closing
    # the menu removes both attributes again.
    tabs = read("js/features/tabs/tabs.js")
    assert "el.setAttribute('aria-expanded'" not in tabs
    assert "anchor.setAttribute('aria-haspopup', 'menu');" in tabs
    assert "anchor.removeAttribute('aria-expanded');" in tabs
    assert "anchor.removeAttribute('aria-haspopup');" in tabs


def test_boot_requests_not_duplicated():
    # Reload fired /approvals/strip twice (connect snapshot replayed
    # the initial fetch) and /settings/providers twice (providers-
    # ready + models-ready both refreshed the offline boundary).
    strip = read("js/features/approvals/strip.js")
    assert "void refresh(true, true);" in strip  # snapshot coalesces
    chat = read("js/features/chat/chat.js")
    assert "configuredProvidersCache" in chat
    assert chat.count("apiFetch('/settings/providers')") == 1


def test_screen_open_duplicate_fetches_shared():
    # Media: two panels asked capabilities; Work: My agents and the
    # delegate picker both listed agents. One shared answer each.
    media = read("js/features/media/media.js")
    assert media.count("apiFetch('/media-edit/capabilities')") == 1
    assert media.count("mediaCapabilities()") >= 3  # helper + 2 panels
    hub = read("js/features/agents/hub.js")
    assert hub.count("apiFetch('/agents', { signal: read.signal })") == 1
    load = hub.split("async function loadMine(bodyEl)", 1)[1].split("const agentFormReads", 1)[0]
    assert "#hubMine" in load and "[data-delegate-agent]" in load
    assert "if (!current()) return" in load


def test_activity_quality_panel_loads_when_seen():
    # The quality panel is far below the fold and fired 4 requests
    # on every Activity open (12 total). It loads near the viewport.
    runs = read("js/features/runs/runs.js")
    assert "new IntersectionObserver" in runs
    assert "Quality checks load when you scroll here." in runs


def test_code_max_steps_label_not_squeezed():
    # At 360px the select (global 7rem min-width) overflowed its
    # label into the next control. Label reserves the real width.
    assert ".ca-iter select{flex:none; width:7rem;}" in SURFACES
    assert ".ca-iter{display:flex; align-items:baseline; gap:var(--space-4); font-size:var(--text-meta); color:var(--text-secondary); flex:none;}" in SURFACES


def test_create_forms_guard_double_submit():
    # Pin-a-fact and team mailbox/task created twice on double tap.
    knowledge = read("js/features/knowledge/knowledge.js")
    assert "one pin in flight" in knowledge
    teams = read("js/features/teams/teams.js")
    assert "one send in flight" in teams
    assert "taskBtn.disabled = true" in teams


def test_plain_words_leftovers():
    library = read("js/features/library/library.js")
    assert "Dry-run preview" not in library
    assert ">Detect stack</button>" not in library
    assert "Preview first (nothing installed)" in library
    runs = read("js/features/runs/runs.js")
    assert "worktrees are created first" not in runs
    assert "separate copies are made first" in runs
    features = read("js/features/tabs/features.js")
    assert "inpaint" not in features

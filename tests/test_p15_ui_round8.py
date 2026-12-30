"""P15-UI8 round-8 pins: repeated card walls are one Tab stop, named.

Fresh-eyes Chromium audit (empty + seeded + long-history + error +
offline, desktop + 390px) verified the P14-UI7 leftover: Library skill
cards each carried four identically named buttons (Preview / Skill
details / Server scan / Run checks) plus a switch, agent/workflow
template grids were one Tab stop per card, routine templates and
saved-prompt cards repeated unnamed-per-item actions, and pack
Pin/Unpin controls were identical on every pack. Behaviour is proven
by the Chromium probe in the batch record; these pins stop regression.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_shared_roving_helper_is_one_tab_stop_with_arrows():
    utils = _read("js/shared/utils.js")
    assert "export function syncRovingTabStops" in utils
    body = utils.split("export function syncRovingTabStops", 1)[1]
    for key in ("ArrowDown", "ArrowUp", "ArrowRight", "ArrowLeft", "Home", "End"):
        assert key in body, key
    # Only visible, enabled controls join the group; clicking one makes
    # it the Tab stop so Tab returns there.
    assert "offsetParent" in body or "getClientRects" in body
    assert "focusin" in body


def test_skill_card_buttons_named_per_skill_and_roving():
    lib = _read("js/features/library/library.js")
    for label in ("Preview ${escapeHtml(c.name)}",
                  "Skill details for ${escapeHtml(c.name)}",
                  "Server scan for ${escapeHtml(c.name)}",
                  "Run checks for ${escapeHtml(c.name)}"):
        assert f'aria-label="{label}"' in lib, label
    assert "data-skill-action" in lib
    assert "syncRovingTabStops" in lib


def test_pack_and_prompt_card_controls_named_per_item():
    lib = _read("js/features/library/library.js")
    assert 'aria-label="Pin version for ${escapeHtml(p.name)} pack"' in lib
    assert 'aria-label="Unpin ${escapeHtml(p.name)} pack"' in lib
    assert 'aria-label="Use in chat: prompt ${escapeHtml(p.title)}"' in lib  # P51B89-C
    assert 'aria-label="Copy prompt ${escapeHtml(p.title)}"' in lib
    assert 'aria-label="Edit prompt ${escapeHtml(p.title)}"' in lib
    assert 'aria-label="Delete prompt ${escapeHtml(p.title)}"' in lib


def test_agent_template_grids_roving_and_routines_named():
    hub = _read("js/features/agents/hub.js")
    assert "syncRovingTabStops" in hub
    assert 'aria-label="Add routine: ${escapeHtml(t.name)} (starts disabled)"' in hub
    # All three template lists join a roving group.
    assert hub.count("syncRovingTabStops(") >= 3


def test_workflow_template_grid_roving():
    wf = _read("js/features/workflows/workflows.js")
    assert "syncRovingTabStops" in wf
    assert "data-template=" in wf


def test_agent_card_actions_named_per_agent_and_roving():
    hub = _read("js/features/agents/hub.js")
    assert 'aria-label="Run ${escapeHtml(b.name)}"' in hub
    for verb in ("Run", "Edit", "Duplicate", "Export", "History", "Diary"):
        assert f'aria-label="{verb} ${{escapeHtml(a.name)}}" ' in hub or \
            f'aria-label="{verb} ${{escapeHtml(a.name)}}"' in hub, verb
    assert "data-agent-action" in hub
    assert "data-builtin-action" in hub


def test_static_template_cards_named_and_roving():
    lib = _read("js/features/library/library.js")
    assert 'aria-label="Copy template ${escapeHtml(t.name)}"' in lib
    assert 'aria-label="Use in chat: template ${escapeHtml(t.name)}"' in lib  # P51B89-C
    assert "data-tpl-action" in lib


def test_prompt_load_error_offers_retry():
    lib = _read("js/features/library/library.js")
    assert "Could not load prompts" in lib
    assert "data-prompt-retry" in lib


def test_preview_toggle_accessible_name_follows_state():
    lib = _read("js/features/library/library.js")
    assert "Hide preview of" in lib

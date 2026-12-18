"""P21-UI14 round-14 pins: loading placeholder semantics + unseen states.

Loading pattern (decided this round, replacing per-placeholder
role=status pile-up and the ~87 placeholders with no semantics):
visual skeleton lines are aria-hidden, the placeholder itself is not
a live region, its panel/region carries aria-busy while loading, and
one polite sr-only summary per surface announces a coalesced
"Loading…" only if loading is still going after a short delay (fast
loads stay silent). Dedicated status lines (id / data-*-status,
reused for outcomes) keep their authored role=status and are not
counted in the summary. Loading-only selects are authored disabled + busy
until real options arrive. Behaviour is proven by the Chromium probe
in the batch record; these pins stop regression.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_loading_placeholders_one_summary_not_pileup():
    surface = _read("js/shared/surface.js")
    # Broader placeholder coverage than settings-hint alone.
    assert "'.settings-hint, .loading, .cmp-muted" in surface
    # Placeholder is not itself a live region; skeleton is hidden.
    assert "removeAttribute('role')" in surface
    assert 'sg-skeleton-inline" aria-hidden="true"' in surface
    # Region carries aria-busy, reconciled when placeholders leave.
    assert "data-sg-busy" in surface
    assert "setAttribute('aria-busy', 'true')" in surface
    assert "removeAttribute('aria-busy')" in surface
    # Exactly one polite summary per surface, delayed + coalesced.
    assert "data-sg-load-sum" in surface
    assert "role', 'status'" in surface or 'role", "status"' in surface \
        or "setAttribute('role', 'status')" in surface
    assert "LOADING_ANNOUNCE_MS" in surface
    # Dedicated outcome status lines keep their role, uncounted.
    assert "const dedicated = el.role === 'status'" in surface  # FIX5-SCREENS aria-live too


def test_loading_only_selects_disabled_until_options_arrive():
    # Authored per surface (lazy modules, off first load): disabled +
    # aria-busy in the template, enabled only with real options.
    hub = _read("js/features/agents/hub.js")
    assert 'data-delegate-agent required disabled aria-busy="true"' in hub
    assert 'aria-label="Model for this run" disabled aria-busy="true"' in hub
    assert "select.disabled = !agents.length" in hub
    assert "modelSelect.disabled = !models.length" in hub
    poster = _read("js/features/design/poster-canvas.js")
    assert 'data-poster-open-list aria-label="Saved posters" disabled aria-busy="true"' in poster
    assert "select.disabled = !posters.length" in poster
    image = _read("js/features/image/image.js")
    assert 'aria-label="Style" disabled aria-busy="true"' in image
    assert "styleEl.disabled = false" in image


def test_workflow_connect_port_keyboard_not_swallowed():
    wf = _read("js/features/workflows/workflows.js")
    # Enter/Space on the nested Connect button must reach the button,
    # not be preventDefault-ed by the node's own key handler.
    assert "event.target.closest('[data-port-out]')) return;" in wf
    # No interactive-inside-role=button; selection is exposed.
    assert 'role="button" tabindex="0"' not in wf
    assert 'role="group" tabindex="0"' in wf
    assert "aria-current" in wf


def test_smooth_scroll_respects_reduced_motion_everywhere():
    for rel in ("js/app.js", "js/shared/surface.js",
                "js/features/workflows/workflows.js"):
        src = _read(rel)
        assert "prefersReducedMotion() ? 'auto' : 'smooth'" in src, rel
        assert "behavior: 'smooth'" not in src, rel


def test_delegate_submit_without_agent_says_so():
    hub = _read("js/features/agents/hub.js")
    assert "if (!agentId || !task) return;" not in hub
    assert "Choose an agent first" in hub

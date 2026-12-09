"""SG-0649 navigate websites and interact with page elements (2026-12-06 batch).

The checked API fixture substitutes the driver, so real browser
acceptance was open. It is now the real-driver probes
(`~/workspace/browser-driver-verify/run_real_driver_probes.mjs`, 29/29
in `test-results/br2-real-driver.log`): probe A navigates, types into
two fields and submits — the local test server receives the filled
values; probe J navigates to a links page, clicks through to an item
page, and structured-extracts the heading and price from the page the
click reached; probe B extracts named fields with a missing selector
as null. These tests pin the Python-side halves the probes cannot
see: the wrapper forwards the navigate / click / type / extract
action list verbatim to the driver payload, and maps the driver's
results (navigate url/title/status, structured extract fields) back
onto the response without inventing any.

No Chromium, no live hosts in this file.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.browser_agent import run_browser_actions  # noqa: E402

PATTERNS = ["127.0.0.1:43311"]
ACTIONS = [
    {"action": "navigate", "url": "http://127.0.0.1:43311/links"},
    {"action": "click", "selector": "#to-item"},
    {"action": "type", "selector": "#name", "text": "Ada"},
    {"action": "extract", "fields": {"title": "h1", "price": ".price"}},
]


def test_wrapper_forwards_navigate_click_type_extract_verbatim(tmp_path):
    """SG-0649: the action list reaches the driver payload unchanged
    (kinds, urls, selectors, typed text, extract schema) — the
    wrapper adds the profile/cancel/pause/scope envelope, never
    rewrites an action."""
    seen: list[dict] = []

    def fake_runner(payload, driver, timeout):
        seen.append(payload)
        return {"results": [
            {"action": "navigate", "ok": True,
             "url": "http://127.0.0.1:43311/links", "title": "Links",
             "status": 200},
            {"action": "click", "ok": True, "selector": "#to-item"},
            {"action": "type", "ok": True, "selector": "#name"},
            {"action": "extract", "ok": True,
             "fields": {"title": "Widget", "price": "$12.00"},
             "missing": []}]}

    result = run_browser_actions("automation", ACTIONS, tmp_path / "run-1",
                                 driver_runner=fake_runner, patterns=PATTERNS)
    assert len(seen) == 1
    assert seen[0]["actions"] == ACTIONS
    assert seen[0]["allowedPatterns"] == PATTERNS
    assert seen[0]["profileDir"].endswith("run-1")
    kinds = [r["action"] for r in result.results]
    assert kinds == ["navigate", "click", "type", "extract"]
    assert result.barrier is None
    assert result.cancelled is False
    assert result.paused is False
    assert result.out_of_scope is False


def test_wrapper_maps_navigate_status_and_structured_extract(tmp_path):
    """SG-0649: navigate results carry url/title/HTTP status and
    structured extract results carry fields — the wrapper returns
    them as the driver reported them (per-field 2000-char cap
    applied, defence in depth)."""
    def fake_runner(payload, driver, timeout):
        return {"results": [
            {"action": "navigate", "ok": True,
             "url": "http://127.0.0.1:43311/item", "title": "Item",
             "status": 200},
            {"action": "extract", "ok": True,
             "fields": {"title": "Widget", "price": "$12.00",
                        "notes": "x" * 3000},
             "missing": []}]}

    result = run_browser_actions(
        "automation",
        [{"action": "navigate", "url": "http://127.0.0.1:43311/item"},
         {"action": "extract",
          "fields": {"title": "h1", "price": ".price", "notes": "#n"}}],
        tmp_path / "run-2", driver_runner=fake_runner, patterns=PATTERNS)
    nav, rec = result.results
    assert (nav["url"], nav["title"], nav["status"]) == (
        "http://127.0.0.1:43311/item", "Item", 200)
    assert rec["fields"]["title"] == "Widget"
    assert rec["fields"]["price"] == "$12.00"
    assert len(rec["fields"]["notes"]) == 2000  # capped by the wrapper


def test_wrapper_rejects_unknown_interaction_action(tmp_path):
    """SG-0649: an action kind the driver cannot perform fails
    validation before anything runs — the wrapper never forwards an
    unknown interaction to the driver."""
    import pytest
    from backend.browser_agent import BrowserActionError

    with pytest.raises(BrowserActionError):
        run_browser_actions(
            "automation",
            [{"action": "hover", "selector": "#menu"}],
            tmp_path / "run-3", driver_runner=lambda *_a: {"results": []},
            patterns=PATTERNS)

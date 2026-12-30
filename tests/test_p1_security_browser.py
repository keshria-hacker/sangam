"""P1 security theme: browser scope + session cleanup (SG-0659/SG-0653).

Fixture-driver tests only — no real browser is launched (no
playwright-core in this environment; real-driver verification stays
BLOCKED per D-S10). Non-vacuous: the out-of-scope tests fail on the
pre-batch wrapper (no result-URL re-validation, no allowedPatterns in
the payload), and the cleanup tests fail without cleanup_browser_profile.
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.browser_agent import (  # noqa: E402
    BrowserActionError,
    check_result_urls_in_scope,
    cleanup_browser_profile,
    run_browser_actions,
    validate_actions,
)

PATTERNS = ["example.com", "*.example.com"]


def test_validate_actions_enforces_limits():
    """SG-0659: 50-action cap + shape validation (timeouts live in driver)."""
    assert validate_actions([{"action": "navigate", "url": "https://example.com"}])
    with pytest.raises(BrowserActionError):
        validate_actions([{"action": "navigate", "url": "https://example.com"}] * 51)
    with pytest.raises(BrowserActionError):
        validate_actions([{"action": "navigate", "url": "https://evil.com"}],
                         patterns=PATTERNS)


def test_check_result_urls_in_scope():
    """SG-0659 (Python side): result URLs re-validated vs the allowlist."""
    results = [
        {"action": "navigate", "ok": True, "url": "https://app.example.com/page"},
        {"action": "navigate", "ok": True, "url": "https://evil.com/steal"},
    ]
    assert check_result_urls_in_scope(results, PATTERNS) == ["https://evil.com/steal"]
    assert check_result_urls_in_scope(results, None) == []
    assert check_result_urls_in_scope(
        [{"action": "navigate", "ok": True, "url": "https://example.com/"}], PATTERNS) == []


def test_run_browser_actions_flags_out_of_scope_redirect(tmp_path):
    """SG-0659: a mid-run redirect to an out-of-scope host is flagged."""
    seen = {}

    def fake_runner(payload, driver, timeout):
        seen["patterns"] = payload.get("allowedPatterns")
        assert payload["actions"][0]["action"] == "navigate"
        return {"results": [
            {"action": "navigate", "ok": True, "url": "https://example.com/start"},
            # The page redirected onward mid-run — the pre-run check never saw this.
            {"action": "navigate", "ok": True, "url": "https://evil.com/phish"},
        ]}

    result = run_browser_actions(
        "automation",
        [{"action": "navigate", "url": "https://example.com/start"}],
        tmp_path, driver_runner=fake_runner, patterns=PATTERNS)
    assert seen["patterns"] == PATTERNS  # the driver gets the allowlist
    assert result.out_of_scope is True
    assert result.out_of_scope_urls == ["https://evil.com/phish"]


def test_run_browser_actions_in_scope_stays_clean(tmp_path):
    """SG-0659: in-scope results are not flagged."""
    def fake_runner(payload, driver, timeout):
        return {"results": [
            {"action": "navigate", "ok": True, "url": "https://app.example.com/a"},
        ]}

    result = run_browser_actions(
        "automation",
        [{"action": "navigate", "url": "https://app.example.com/a"}],
        tmp_path, driver_runner=fake_runner, patterns=PATTERNS)
    assert result.out_of_scope is False
    assert result.out_of_scope_urls == []


def test_run_browser_actions_honours_driver_out_of_scope_flag(tmp_path):
    """SG-0659: a driver that reports out_of_scope itself is trusted."""
    def fake_runner(payload, driver, timeout):
        return {"results": [{"action": "navigate", "ok": False,
                             "out_of_scope": True, "url": "https://evil.com/"}],
                "out_of_scope": True,
                "out_of_scope_urls": ["https://evil.com/"]}

    result = run_browser_actions(
        "automation",
        [{"action": "navigate", "url": "https://example.com"}],
        tmp_path, driver_runner=fake_runner, patterns=PATTERNS)
    assert result.out_of_scope is True
    assert "https://evil.com/" in result.out_of_scope_urls


def test_cleanup_browser_profile_removes_state_keeps_artefacts(tmp_path):
    """SG-0653 (D-S8): cookies/storage/caches go; screenshots/downloads stay."""
    profile = tmp_path / "run-1"
    (profile / "screenshots").mkdir(parents=True)
    (profile / "downloads").mkdir(parents=True)
    (profile / "screenshots" / "shot.png").write_bytes(b"png")
    (profile / "downloads" / "file.pdf").write_bytes(b"pdf")
    (profile / "Default").mkdir()
    (profile / "Default" / "Cookies").write_text("session=abc", encoding="utf-8")
    (profile / "Local Storage").mkdir()
    (profile / "Local Storage" / "leveldb").mkdir()
    (profile / "cancel.requested").write_text("", encoding="utf-8")
    out = cleanup_browser_profile(profile)
    assert "Default" in out["removed"]
    assert "Local Storage" in out["removed"]
    assert "cancel.requested" in out["removed"]
    assert set(out["kept"]) == {"screenshots", "downloads"}
    assert (profile / "screenshots" / "shot.png").exists()
    assert (profile / "downloads" / "file.pdf").exists()
    assert not (profile / "Default").exists()
    assert out["errors"] == []


def test_cleanup_browser_profile_missing_dir_is_noop(tmp_path):
    out = cleanup_browser_profile(tmp_path / "no-such-profile")
    assert out == {"removed": [], "kept": [], "errors": []}


def test_driver_scope_function_matches_python_check_scope():
    """SG-0659: the driver's isUrlInScope mirrors check_scope exactly.

    Extracts the shipped function source from browser_driver.mjs and
    runs it under node against the same vectors as test_check_scope —
    so the test exercises the shipped driver code, not a copy.
    """
    driver = _ROOT / "mainfiles" / "backend" / "browser_driver.mjs"
    source = driver.read_text(encoding="utf-8")
    match = re.search(r"function isUrlInScope\(url, patterns\) \{.*?\n\}\n",
                      source, re.DOTALL)
    assert match, "isUrlInScope not found in the driver"
    vectors = [
        ("https://example.com/app", ["example.com"], True),
        ("https://app.example.com/", ["*.example.com"], True),
        ("https://example.com/", ["*.example.com"], False),  # apex, not subdomain
        ("https://evil.com/", ["example.com"], False),
        ("https://example.com.evil.com/", ["example.com"], False),
        ("https://example.com/", [], False),  # empty allowlist denies all
        ("not a url", ["example.com"], False),
    ]
    cases = ", ".join(
        f"[{url!r}, {patterns!r}, {str(expected).lower()}]"
        for url, patterns, expected in vectors)
    script = (
        match.group(0)
        + "\nconst cases = [" + cases + "];\n"
        + "const bad = cases.filter(([u, p, e]) => isUrlInScope(u, p) !== e);\n"
        + "if (bad.length) { console.error(JSON.stringify(bad)); process.exit(1); }\n"
        + "console.log('driver scope vectors OK');\n"
    )
    proc = subprocess.run(["node", "--input-type=module", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_driver_syntax_valid():
    """SG-0659: the edited driver still parses (node --check)."""
    proc = subprocess.run(["node", "--check",
                           str(_ROOT / "mainfiles" / "backend" / "browser_driver.mjs")],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr

"""SG-0648 sandboxed browser environment — containment, Python side (2026-12-06 batch).

The row's decision text was STALE ("no playwright-core is installed"):
the December 5 batch verified SG-0658 containment with real-driver
probes (23/23, playwright-core 1.65.2, local test server only) and this
batch re-runs and extends them
(`~/workspace/browser-driver-verify/run_real_driver_probes.mjs`, 29/29
in `test-results/br2-real-driver.log`): pages cannot fetch file://
URLs (including host credentials), storage/cookies set in one run's
profile are invisible in another's, out-of-scope network is stopped,
and browser state lands in the profile dir. The probes are the
acceptance evidence for containment; these tests pin the Python-side
halves that the probes cannot see:

- the wrapper hands the driver an isolated, per-run profile dir (two
  runs get two distinct dirs);
- profile cleanup of one run never touches another run's profile;
- the driver launches Chromium with --no-sandbox, recorded as a
  deployment-environment property (the sandbox cannot be enabled in
  this environment at all — probed 2026-12-05: refused as root,
  SIGTRAP as non-root), not a driver toggle — so the flag is pinned
  here rather than silently dropped.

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

from backend.browser_agent import cleanup_browser_profile, run_browser_actions  # noqa: E402

PATTERNS = ["example.com"]
ACTIONS = [{"action": "navigate", "url": "https://example.com"}]


def _recording_runner(payloads):
    def runner(payload, driver, timeout):
        payloads.append(payload)
        return {"results": [{"action": "navigate", "ok": True,
                             "url": "https://example.com", "title": "Home"}]}
    return runner


def test_wrapper_hands_driver_isolated_per_run_profile_dirs(tmp_path):
    """SG-0648: two runs get two distinct profile dirs, each passed to
    the driver as its isolated profileDir (never a shared profile)."""
    payloads: list[dict] = []
    run_browser_actions("automation", ACTIONS, tmp_path / "run-1",
                        driver_runner=_recording_runner(payloads),
                        patterns=PATTERNS)
    run_browser_actions("automation", ACTIONS, tmp_path / "run-2",
                        driver_runner=_recording_runner(payloads),
                        patterns=PATTERNS)
    assert len(payloads) == 2
    first, second = payloads[0]["profileDir"], payloads[1]["profileDir"]
    assert first != second
    assert first.endswith("run-1") and second.endswith("run-2")
    assert Path(first).is_dir() and Path(second).is_dir()


def test_cleanup_one_profile_leaves_another_run_intact(tmp_path):
    """SG-0648: cleaning run 1's browser state never touches run 2's
    profile — the per-run boundary the real-driver probes assume."""
    for run_id in ("run-1", "run-2"):
        profile = tmp_path / run_id
        (profile / "Default").mkdir(parents=True)
        (profile / "Default" / "Cookies").write_text("session=abc", encoding="utf-8")
        (profile / "downloads").mkdir()
        (profile / "downloads" / "file.pdf").write_bytes(b"pdf")
    out = cleanup_browser_profile(tmp_path / "run-1")
    assert "Default" in out["removed"]
    assert not (tmp_path / "run-1" / "Default").exists()
    assert (tmp_path / "run-1" / "downloads" / "file.pdf").exists()
    # Run 2 is untouched: its cookies and its download both survive.
    assert (tmp_path / "run-2" / "Default" / "Cookies").read_text(encoding="utf-8") == "session=abc"
    assert (tmp_path / "run-2" / "downloads" / "file.pdf").exists()


def test_driver_pins_no_sandbox_as_deployment_property():
    """SG-0648: the shipped driver launches Chromium with --no-sandbox
    and says why — the sandbox cannot be enabled in this environment
    at all, so the flag is a deployment-environment property, not a
    driver toggle. If a sandbox-capable host drops the flag, this test
    must be updated with it (it pins the boundary deliberately)."""
    source = (_ROOT / "mainfiles" / "backend" / "browser_driver.mjs").read_text(encoding="utf-8")
    assert "'--no-sandbox'" in source
    assert "deployment-environment property" in source or "cannot be enabled" in source

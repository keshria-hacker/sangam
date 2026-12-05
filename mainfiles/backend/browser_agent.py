"""
browser_agent.py — Batch 2 browser agent (Python wrapper).

TWO separately-gated modes, never one merged tool:
- mode="automation": QA / forms / extraction on allowlisted own sites
  plus public, non-authenticated research pages.
- mode="security-test": client-side probing of the user's own
  allowlisted app.

Each mode needs its own approval flag on the security run (see
security_guardrails.SecurityRun); this wrapper only validates the
mode string — the route enforces the per-mode flag.

The driver is browser_driver.mjs (Node + playwright-core, isolated
profile dir under the workspace, never the user's daily profile).
If Node, the driver file, or the Playwright engine is unavailable,
run_actions raises BrowserDriverUnavailable and the route returns
503 — it never fabricates results. Tests inject ``driver_runner``
and never launch a real browser.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Callable

MODES = ("automation", "security-test")
# SG-0652: "download" is a validated action shape ({action, url}) but
# is NEVER forwarded to the driver — the route handles downloads
# server-side via security_guardrails.fetch_download. run_browser_actions
# raises if one ever reaches it (defence in depth).
ACTIONS = ("navigate", "click", "type", "extract", "screenshot", "download")

DRIVER_TIMEOUT_SECONDS = 120.0

# SG-0654: in-process live registry for browser runs in flight.
# Keyed by run_id -> {"mode", "started_at" (ISO UTC)}. The driver is
# synchronous with no per-action progress channel, so this is the whole
# live signal: an in-flight flag plus mode and start time. It is
# in-process only and does not survive a restart or span workers;
# screenshots on disk (listed by the live route) are the durable part.
_BROWSER_LIVE: dict[str, dict[str, str]] = {}
_BROWSER_LIVE_LOCK = threading.Lock()

# SG-0655: cancel registry, kept next to _BROWSER_LIVE under the same
# lock so the route / live endpoint see cancel_requested atomically
# with the in-flight flag. Same limits as the live registry:
# in-process only, does not survive a restart or span workers. The
# on-disk marker (cancel.requested under the run's profile dir) is the
# second home for the flag — it is what the Node driver polls, since
# the driver cannot see this process's memory. "Cancelled" describes
# the browser INVOCATION, never the run: run.status is untouched
# (a run is already terminal SUCCEEDED before browsing starts).
_BROWSER_CANCEL: set[str] = set()
CANCEL_MARKER_NAME = "cancel.requested"


def request_browser_cancel(run_id: str) -> None:
    """Record a cancel request for an in-flight browser run (SG-0655)."""
    with _BROWSER_LIVE_LOCK:
        _BROWSER_CANCEL.add(run_id)


def is_browser_cancel_requested(run_id: str) -> bool:
    """True when a cancel has been requested and not yet cleared."""
    with _BROWSER_LIVE_LOCK:
        return run_id in _BROWSER_CANCEL


def clear_browser_cancel(run_id: str) -> None:
    """Clear a run's cancel request (SG-0655). No-op when absent."""
    with _BROWSER_LIVE_LOCK:
        _BROWSER_CANCEL.discard(run_id)


def cancel_marker_path(profile_dir: str | Path) -> Path:
    """On-disk cancel marker for a run's profile dir (SG-0655)."""
    return Path(profile_dir) / CANCEL_MARKER_NAME


def create_cancel_marker(profile_dir: str | Path) -> Path:
    """Create the on-disk cancel marker the driver polls (SG-0655)."""
    profile = Path(profile_dir)
    profile.mkdir(parents=True, exist_ok=True)
    marker = cancel_marker_path(profile)
    marker.touch(exist_ok=True)
    return marker


def cancel_marker_exists(profile_dir: str | Path) -> bool:
    """True when the on-disk cancel marker exists (SG-0655)."""
    try:
        return cancel_marker_path(profile_dir).is_file()
    except OSError:
        return False


def clear_cancel_marker(profile_dir: str | Path) -> None:
    """Remove the on-disk cancel marker, if present (SG-0655)."""
    try:
        cancel_marker_path(profile_dir).unlink(missing_ok=True)
    except OSError:
        pass


def set_browser_live(run_id: str, mode: str) -> None:
    """Mark a browser run in flight (SG-0654)."""
    with _BROWSER_LIVE_LOCK:
        _BROWSER_LIVE[run_id] = {
            "mode": mode,
            "started_at": datetime.now(UTC).isoformat(),
        }


def clear_browser_live(run_id: str) -> None:
    """Clear a browser run's in-flight flag (SG-0654)."""
    with _BROWSER_LIVE_LOCK:
        _BROWSER_LIVE.pop(run_id, None)


def get_browser_live(run_id: str) -> dict[str, str] | None:
    """Copy of the in-flight entry for a run, or None (SG-0654)."""
    with _BROWSER_LIVE_LOCK:
        entry = _BROWSER_LIVE.get(run_id)
        return dict(entry) if entry is not None else None


def list_browser_live() -> dict[str, dict[str, str]]:
    """Copy of the whole in-flight registry (SG-0654)."""
    with _BROWSER_LIVE_LOCK:
        return {run_id: dict(entry) for run_id, entry in _BROWSER_LIVE.items()}

# SG-0656: access-barrier detection is detection-only. It never bypasses
# a barrier, never retries past one, and never echoes typed text,
# password-field values, or full page text — evidence is a matched
# signal phrase, a page title, or a URL only, capped at 200 chars.
_EVIDENCE_MAX_CHARS = 200
# URL path/query tokens that mark a redirect to a gate (matched as whole
# tokens, so "/author/" or "?q=authentication" do not fire).
_URL_BARRIER_TOKENS = {
    "login": "login", "signin": "login", "sign-in": "login",
    "auth": "login", "captcha": "captcha", "challenge": "captcha",
}
_CAPTCHA_MARKERS = ("recaptcha", "hcaptcha", "captcha",
                    "verify you are human", "verify you're human",
                    "i'm not a robot")
_DENIED_MARKERS = ("access denied", "403 forbidden", "forbidden")
_TIMEOUT_MARKERS = ("timeout", "timed out")


from .security_guardrails import validate_download_url


class BrowserDriverUnavailable(RuntimeError):
    """Node, the driver script, or the Playwright engine is missing."""


class BrowserActionError(ValueError):
    """An action list failed validation before anything ran."""


def validate_actions(actions: object, patterns: list[str] | None = None) -> list[dict]:
    """Validate an action list. Raises BrowserActionError on bad input.

    When ``patterns`` (the user's allowlist) is given, every navigate
    and download URL is also validated against it via
    validate_download_url — scheme, credentials, host, scope — so a
    bad URL fails before anything runs. The route is the authoritative
    gate and always passes patterns; direct callers without patterns
    get shape validation only.
    """
    if not isinstance(actions, list) or not actions:
        raise BrowserActionError("actions must be a non-empty list")
    if len(actions) > 50:
        raise BrowserActionError("at most 50 actions per browser run")
    clean: list[dict] = []
    for i, action in enumerate(actions):
        if not isinstance(action, dict):
            raise BrowserActionError(f"action {i} is not an object")
        kind = action.get("action")
        if kind not in ACTIONS:
            raise BrowserActionError(f"action {i}: unknown action {kind!r}")
        if kind in ("navigate", "download") and not action.get("url"):
            raise BrowserActionError(f"action {i}: {kind} needs url")
        if kind in ("click", "type") and not action.get("selector"):
            raise BrowserActionError(f"action {i}: {kind} needs selector")
        if kind == "type" and "text" not in action:
            raise BrowserActionError(f"action {i}: type needs text")
        if patterns is not None and kind in ("navigate", "download"):
            try:
                validate_download_url(str(action.get("url") or ""), patterns)
            except ValueError as exc:
                raise BrowserActionError(f"action {i}: {exc}") from exc
        clean.append({k: v for k, v in action.items()
                      if k in ("action", "url", "selector", "text", "name")})
    return clean


@dataclass
class BrowserResult:
    mode: str
    results: list[dict]
    screenshot_paths: list[str]
    # SG-0656: detector output for the run, or None when no barrier fired.
    barrier: dict | None = None
    # SG-0655: True when the invocation was cancelled (stop after the
    # current action). Partial results / screenshots are still in
    # results / screenshot_paths; the run itself is not "cancelled".
    cancelled: bool = False
    # SG-0659: True when any result URL left the approved scope mid-run
    # (redirect / onward navigation the pre-run check could not see).
    # The offending URLs are listed; the driver stops the run at the
    # first out-of-scope navigation, so this is detection + audit on
    # top of the driver's prevention.
    out_of_scope: bool = False
    out_of_scope_urls: list[str] = field(default_factory=list)


# ------------------------------------------------------------ SG-0653 profile cleanup

#: Profile entries that survive cleanup: the user's artefacts. Everything
#: else in the run profile is browser state (cookies, storage, caches,
#: service workers) and is removed at run end (decision D-S8).
_PROFILE_KEEP_DIRS = ("screenshots", "downloads")


def cleanup_browser_profile(profile_dir: str | Path,
                            keep: tuple[str, ...] = _PROFILE_KEEP_DIRS) -> dict:
    """Remove browser state from a run's profile dir, keeping artefacts.

    Returns ``{removed, kept, kept_paths}``. A missing dir is a no-op
    (``removed: 0``). Failures on individual entries are collected and
    reported, never raised — cleanup must never break the run response.
    """
    profile = Path(profile_dir)
    removed, kept, errors = [], [], []
    if not profile.is_dir():
        return {"removed": [], "kept": [], "errors": []}
    for entry in sorted(profile.iterdir()):
        if entry.name in keep and entry.is_dir():
            kept.append(entry.name)
            continue
        try:
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry)
            else:
                entry.unlink()
            removed.append(entry.name)
        except OSError as exc:
            errors.append(f"{entry.name}: {exc}")
    return {"removed": removed, "kept": kept, "errors": errors}


def check_result_urls_in_scope(results: list[dict],
                               patterns: list[str] | None) -> list[str]:
    """SG-0659 (Python side): every result URL re-validated vs the allowlist.

    Returns the out-of-scope URLs (empty when in scope or when no
    patterns were given). Mirrors the driver's own check; the driver
    prevents, this detects + audits.
    """
    if not patterns:
        return []
    from .security_guardrails import check_scope
    bad: list[str] = []
    for result in results or []:
        if not isinstance(result, dict):
            continue
        url = result.get("url")
        if isinstance(url, str) and url and not check_scope(url, patterns):
            bad.append(url)
    return bad


def _evidence(text: str) -> str:
    """Cap detector evidence; callers only ever pass a signal phrase,
    a page title, a URL, or a short driver error — never page text or
    typed values."""
    return str(text or "")[:_EVIDENCE_MAX_CHARS]


def _url_barrier(url: object) -> dict | None:
    if not isinstance(url, str) or not url:
        return None
    lowered = url.lower()
    # Path + query only (drop scheme/host so a host like login.example.com
    # alone does not fire); split into tokens on URL delimiters.
    rest = re.sub(r"^[a-z][a-z0-9+.-]*://[^/?#]*", "", lowered)
    tokens = re.split(r"[/:?&#=._-]+", rest)
    for token in tokens:
        kind = _URL_BARRIER_TOKENS.get(token)
        if kind:
            return {"kind": kind, "signal": f"redirect to {token} URL",
                    "evidence": _evidence(url)}
    return None


def _check_text_markers(text: str) -> dict | None:
    """Markers inside extracted page text. A lone 'login'/'account'
    word in ordinary prose deliberately does NOT fire: login needs a
    sign-in phrase together with a password prompt, and CAPTCHA /
    access-denied need their own challenge markers."""
    lowered = text.lower()
    for marker in _CAPTCHA_MARKERS:
        if marker in lowered:
            return {"kind": "captcha", "signal": f"challenge marker: {marker}",
                    "evidence": _evidence(marker)}
    for marker in _DENIED_MARKERS:
        if marker in lowered:
            return {"kind": "access_denied", "signal": f"denied marker: {marker}",
                    "evidence": _evidence(marker)}
    if ("sign in" in lowered or "log in" in lowered) and "password" in lowered:
        return {"kind": "login",
                "signal": "sign-in prompt with password",
                "evidence": "sign-in prompt with password"}
    return None


def detect_access_barrier(results: list[dict]) -> dict | None:
    """Detect a login / CAPTCHA / access-denied barrier from driver
    output, and nothing else.

    Pure function over the existing per-action results (navigate url +
    title, extract text, per-action error). Returns
    {"kind", "signal", "evidence"} or None. Timeout and other
    mechanical failures return None — they are errors/unknown, never
    a barrier. Evidence is a matched signal phrase, a page title, or
    a URL only (<=200 chars); typed text, password-field values, and
    full page text are never returned. Detection stops the run and
    hands off to the user; it never bypasses, logs in, or retries.
    """
    if not isinstance(results, list):
        return None
    for result in results:
        if not isinstance(result, dict):
            continue
        # 1. Redirect to a login/auth/captcha/challenge URL.
        hit = _url_barrier(result.get("url"))
        if hit:
            return hit
        error = result.get("error")
        if isinstance(error, str) and error:
            lowered_err = error.lower()
            # 2. Mechanical failure (e.g. timeout) is not a barrier.
            if any(m in lowered_err for m in _TIMEOUT_MARKERS):
                continue
            if re.search(r"\b401\b|\b403\b", lowered_err):
                return {"kind": "access_denied",
                        "signal": "HTTP 401/403 in driver error",
                        "evidence": _evidence(error)}
        title = result.get("title")
        if isinstance(title, str) and title:
            lowered_title = title.lower()
            for marker in _CAPTCHA_MARKERS:
                if marker in lowered_title:
                    return {"kind": "captcha",
                            "signal": f"challenge marker in title: {marker}",
                            "evidence": _evidence(title)}
            if ("sign in" in lowered_title or "log in" in lowered_title
                    or "login" in lowered_title):
                return {"kind": "login",
                        "signal": "login page title",
                        "evidence": _evidence(title)}
        text = result.get("text")
        if isinstance(text, str) and text:
            hit = _check_text_markers(text)
            if hit:
                return hit
    return None


def default_driver_path() -> Path:
    return Path(__file__).resolve().parent / "browser_driver.mjs"


def _default_runner(payload: dict, driver: Path, timeout: float) -> dict:
    if not driver.exists():
        raise BrowserDriverUnavailable(f"Browser driver not found: {driver}")
    node = "node"
    try:
        proc = subprocess.run(
            [node, str(driver)], input=json.dumps(payload), capture_output=True,
            text=True, timeout=timeout)
    except FileNotFoundError as exc:
        raise BrowserDriverUnavailable("Node.js is not available") from exc
    except subprocess.TimeoutExpired as exc:
        raise BrowserDriverUnavailable(f"Browser driver timed out after {timeout}s") from exc
    try:
        parsed = json.loads(proc.stdout.strip().splitlines()[-1]) if proc.stdout.strip() else {}
    except (json.JSONDecodeError, IndexError) as exc:
        raise BrowserDriverUnavailable(f"Browser driver returned unparsable output: {proc.stderr[:500]}") from exc
    if proc.returncode != 0 or parsed.get("error"):
        raise BrowserDriverUnavailable(
            parsed.get("error") or f"Browser driver failed (exit {proc.returncode}): {proc.stderr[:500]}")
    return parsed


def run_browser_actions(mode: str, actions: list[dict], profile_dir: str | Path,
                        driver_runner: Callable[[dict, Path, float], dict] | None = None,
                        driver: Path | None = None,
                        timeout: float = DRIVER_TIMEOUT_SECONDS,
                        patterns: list[str] | None = None) -> BrowserResult:
    """Run a validated action list through the driver.

    ``driver_runner`` is the injection point for tests (a fake driver);
    production always uses the real Node driver. Every caller must log
    the returned actions + screenshot paths to the audit table.
    ``patterns`` (allowlist) re-validates navigate URLs as defence in
    depth — the route already did so. Download actions are never
    forwarded to the driver: they are handled server-side by the route,
    so one reaching here is rejected outright.
    """
    if mode not in MODES:
        raise BrowserActionError(f"Unknown browser mode {mode!r}; expected one of {MODES}")
    clean = validate_actions(actions, patterns=patterns)
    if any(a["action"] == "download" for a in clean):
        raise BrowserActionError(
            "download actions are handled server-side and are never sent to the driver")
    profile = Path(profile_dir)
    profile.mkdir(parents=True, exist_ok=True)
    # SG-0655: the driver polls this marker file at the top of each
    # action iteration and breaks (keeping partial results +
    # screenshots) when it appears. The in-process flag is the route's
    # view; the file is the driver's view.
    # SG-0659: the driver receives the allowlist so it can re-check the
    # live URL after every navigate/click (continuous scope enforcement —
    # the pre-run check alone cannot see redirects or onward navigation).
    payload = {"actions": clean, "profileDir": str(profile),
               "cancelFile": str(cancel_marker_path(profile)),
               "allowedPatterns": list(patterns or [])}
    runner = driver_runner or _default_runner
    parsed = runner(payload, driver or default_driver_path(), timeout)
    results = parsed.get("results", [])
    screenshots = [r["screenshot"] for r in results
                   if isinstance(r, dict) and r.get("screenshot")]
    # SG-0659 (Python side): re-validate every result URL against the
    # same allowlist — detection + audit on top of driver prevention.
    # A fake/older driver that ignores allowedPatterns still yields a
    # flagged result here.
    bad_urls = check_result_urls_in_scope(results, patterns)
    out_of_scope = bool(bad_urls) or bool(parsed.get("out_of_scope"))
    # SG-0655: cancelled when the driver says so (its own marker
    # result or a "cancelled" flag), or when the on-disk marker
    # appeared while it ran — a fake / older driver that ignores the
    # file still yields a cancelled result here.
    cancelled = bool(parsed.get("cancelled")) or cancel_marker_exists(profile) or any(
        isinstance(r, dict) and r.get("cancelled") for r in results)
    # SG-0659: merge the driver's own out-of-scope flag with the
    # Python re-validation (either side may have seen it first).
    if parsed.get("out_of_scope_urls"):
        for url in parsed["out_of_scope_urls"]:
            if isinstance(url, str) and url not in bad_urls:
                bad_urls.append(url)
    return BrowserResult(mode=mode, results=results, screenshot_paths=screenshots,
                         barrier=detect_access_barrier(results),
                         cancelled=cancelled,
                         out_of_scope=out_of_scope or bool(bad_urls),
                         out_of_scope_urls=bad_urls)

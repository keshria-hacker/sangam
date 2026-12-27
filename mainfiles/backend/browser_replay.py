"""
browser_replay.py — P3-42 verified-action replay cache for browser automation.

Idea-level adaptation of the tester-army/e2e VERIFIED-ACTION REPLAY
CACHE (reference #49, cluster-E survey; Apache-2.0, no code copied):
once an agent step is confirmed by a following verification step, the
runner records the exact actions (control, value) as JSON and replays
them on later runs with ZERO model calls, waking the agent only when
the app changes; a strict mode fails instead of self-healing.

Sangam's shape of that idea (decisions in batches/P3-42.md):

- The "recorder" is the browser POST + P3-17 post-run judge: a
  recording is built only from a run whose every step returned ok
  AND whose outcome was verified — either the judge verdict
  ``success is True`` or a final ``extract`` verification step whose
  returned text contains the recorded substring. An unverified run
  is never stored.
- Recordings live in a SEPARATE file store (one JSON file per name),
  not alongside the run: the SG-0653 profile cleanup wipes the run
  profile dir at the end of every run, so a recording stored there
  would delete itself. Each recording still carries ``source_run_id``.
- A recording never contains a secret, a password-like ``type``, a
  consequential action (``submit`` / D-BR-1 click — replay must never
  bypass the review gate), or a download. Such a slice is refused.
- Replay executes only recorded actions through the injected runner:
  it takes no model/planner dependency at all, so a clean replay
  makes zero model calls by construction. The replay report says
  which steps replayed, which healed (via a fallback locator recorded
  at record time), and which woke the agent. Steps after the first
  stale step ran in pass 1 but are reported ``after_failure`` — their
  outcome is not trusted and they are never counted as replayed.
- Strict mode (``replay_strict``) fails the replay on a stale step or
  a failed verify check instead of self-healing. Default is
  non-strict.
- App-change detection is the live per-step check; the fingerprint
  (git HEAD + targets hash at record time) is advisory only.
- A fresh verified run with the same ``record_as`` name overwrites
  the recording — the healed sequence becomes the new recording.

This module is pure logic + the file store; the route
(``api_routes/security_routes.py``) owns the driver invocation, the
judge call, the audit rows, and the response. ``execute_replay``
is the driver-facing executor used by the route's heal path and by
tests: ``runner`` is a callable ``(actions) -> list[result dicts]``
wrapping ``run_browser_actions``.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from .browser_agent import (
    _is_credential_field,
    consequential_action,
    redact_actions,
)
from .json_store import atomic_write_text
from .python_child import no_window_kwargs

RECORDING_VERSION = 1
RECORDING_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
RECORDING_FILENAME_SUFFIX = ".json"
# Credential fields are judged exactly as browser_agent's fill
# plan judges them (selector or accessible name, RAE-C).
# Audit-row poc_reference cap discipline (same as the judge): the
# compact report must stay small.
_COMPACT_REPORT_MAX_CHARS = 1900
_MAX_STEPS = 50


class RecordingError(ValueError):
    """A recording is invalid, refused, or missing."""


def validate_recording_name(name: object) -> str:
    """A recording name, or raise RecordingError.

    Bare names only (no path separators): the name becomes a filename
    under the replay store, so anything else is a traversal risk.
    """
    if not isinstance(name, str) or not RECORDING_NAME_RE.fullmatch(name):
        raise RecordingError(
            "recording name must match [A-Za-z0-9][A-Za-z0-9_-]{0,63}")
    return name


def _action_target(action: dict) -> str:
    """Canonical target of one action (selector, or role/name)."""
    selector = action.get("selector")
    if isinstance(selector, str) and selector:
        return f"selector:{selector}"
    a11y = action.get("a11y")
    if isinstance(a11y, dict):
        return f"a11y:{a11y.get('role') or '?'}/{a11y.get('name') or '?'}"
    url = action.get("url")
    if isinstance(url, str) and url:
        return f"url:{url}"
    return action.get("action") or "?"


def _targets_hash(actions: list[dict]) -> str:
    canonical = json.dumps([_action_target(a) for a in actions],
                           sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def _git_commit() -> str:
    """Current HEAD short hash, or "unknown" (best-effort only)."""
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=5, check=False, **no_window_kwargs())
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return "unknown"


def app_fingerprint(actions: list[dict]) -> dict:
    """Advisory fingerprint of the app at record time (D-P342-10).

    The commit is best-effort; the targets hash is exact. Neither
    ever fails or skips a replay by itself — the live per-step check
    is the authoritative app-change detection.
    """
    return {"commit": _git_commit(),
            "targets_hash": _targets_hash(actions)}


def _is_password_like(action: dict) -> bool:
    a11y = action.get("a11y") if isinstance(
        action.get("a11y"), dict) else {}
    return _is_credential_field(
        str(action.get("selector") or ""),
        str(a11y.get("name") or ""))


def _validate_fallback(fallback: object, index: int) -> dict:
    """One recorded fallback locator: {selector} or {a11y}.

    A fallback is an ALTERNATE address for the same control, never a
    different action: it carries no text/value of its own (the step's
    own value is reused with the fallback target).
    """
    if not isinstance(fallback, dict):
        raise RecordingError(
            f"fallback for step {index} must be an object")
    selector = fallback.get("selector")
    a11y = fallback.get("a11y")
    if selector is not None:
        if (not isinstance(selector, str) or not selector.strip()
                or len(selector) > 512):
            raise RecordingError(
                f"fallback for step {index}: selector must be a "
                "non-empty string")
        return {"selector": selector.strip()}
    if a11y is not None:
        if not isinstance(a11y, dict):
            raise RecordingError(
                f"fallback for step {index}: a11y must be an object")
        role = a11y.get("role")
        name = a11y.get("name")
        if (not isinstance(role, str) or not role.strip()
                or not isinstance(name, str) or not name.strip()
                or len(name) > 512):
            raise RecordingError(
                f"fallback for step {index}: a11y needs a non-empty "
                "role and name")
        clean: dict = {"role": role.strip(), "name": name}
        if isinstance(a11y.get("exact"), bool):
            clean["exact"] = a11y["exact"]
        return {"a11y": clean}
    raise RecordingError(
        f"fallback for step {index} needs a selector or an a11y ref")


def _extract_text_of(result: dict) -> str:
    """Searchable text of one driver result (text + field values)."""
    parts: list[str] = []
    text = result.get("text")
    if isinstance(text, str):
        parts.append(text)
    fields = result.get("fields")
    if isinstance(fields, dict):
        for value in fields.values():
            if isinstance(value, str):
                parts.append(value)
    title = result.get("title")
    if isinstance(title, str):
        parts.append(title)
    return "\n".join(parts)


def verify_result_contains(results: list[dict], text: str) -> bool:
    """True when the FINAL extract result contains ``text``.

    The verification is the following step in the e2e sense: the
    last action of the recorded flow must be an ``extract`` whose
    returned text (or a structured field value) contains the recorded
    substring. A missing final extract, or a final extract without
    the text, is a failed verification — never a pass.
    """
    if not isinstance(text, str) or not text:
        return False
    if not results:
        return False
    last = results[-1]
    if not isinstance(last, dict) or last.get("action") != "extract":
        return False
    if last.get("ok") is not True:
        return False
    return text in _extract_text_of(last)


def _check_results_align(actions: list[dict],
                         results: list[dict]) -> None:
    """Results must align 1:1 with the actions and every step must
    have succeeded cleanly — no marker result, no failed step."""
    if not isinstance(results, list) or len(results) != len(actions):
        raise RecordingError(
            "results do not align 1:1 with the recorded actions")
    for i, result in enumerate(results):
        if not isinstance(result, dict):
            raise RecordingError(f"result {i} is not an object")
        if result.get("action") in ("barrier", "scope") \
                or result.get("paused") or result.get("cancelled"):
            raise RecordingError(
                f"result {i} is a barrier/scope/pause/cancel marker — "
                "the run did not complete cleanly")
        if result.get("ok") is not True:
            raise RecordingError(
                f"step {i} ({_action_target(actions[i])}) did not "
                "succeed — only fully successful runs are recorded")


def _check_recordable_step(action: dict, index: int) -> None:
    """One step's safety gate (D-P342-4): a recording never contains
    a secret, a password-like type, a consequential action, or a
    download. Raises RecordingError on the first violation."""
    if not isinstance(action, dict):
        raise RecordingError(f"action {index} is not an object")
    kind = action.get("action")
    if kind == "download":
        raise RecordingError(
            f"step {index}: downloads are handled server-side and are "
            "never recorded")
    if kind == "type" and action.get("secret") is not None:
        raise RecordingError(
            f"step {index}: a type action carrying a secret is never "
            "recorded — the value is not replayable")
    if kind == "type" and _is_password_like(action):
        raise RecordingError(
            f"step {index}: a type into a password-like field is never "
            "recorded")
    if consequential_action(action) is not None:
        raise RecordingError(
            f"step {index}: a consequential action is never recorded — "
            "replay must not bypass the review gate")


def _check_fallback_target(action: dict, fallback: dict,
                           index: int) -> None:
    """RAE-C: a fallback re-addresses the step when it heals, so
    the fallback target is judged like the step itself — an
    ordinary #menu click with a #buy-now fallback, or a #name
    type with a #password fallback, must not record/replay."""
    applied = {k: v for k, v in action.items()
               if k not in ("selector", "a11y")}
    applied.update(fallback)
    if applied.get("action") == "type" and _is_password_like(applied):
        raise RecordingError(
            f"step {index}: a fallback into a credential field is "
            "never recorded")
    if consequential_action(applied) is not None:
        raise RecordingError(
            f"step {index}: a fallback to a consequential control "
            "is never recorded — replay must not bypass the "
            "review gate")


def build_recording(  # noqa: PLR0913 — one builder call, all inputs
        # named at the call site; a params object would hide them
        *, name: str, actions: list[dict],
        results: list[dict], source_run_id: str,
        judge: dict | None = None,
        verify_contains: str | None = None,
        fallbacks: dict | None = None,
        mode: str = "automation",
        execution_mode: str = "selector") -> dict:
    """Build a verified recording from a finished run, or refuse.

    Refusals (RecordingError) — an unverified or unsafe sequence must
    never become a replay cache entry:
    - result/action count mismatch, or any result not ``ok``;
    - a marker result (barrier / scope / paused / cancelled) in the
      results — the run did not complete cleanly;
    - no verification: neither a judge verdict with success True nor
      a ``verify_contains`` substring matched by the final extract;
    - an unsafe step: ``secret`` on a type, a password-like type
      selector, a consequential action (submit / D-BR-1 click), or a
      download action;
    - a malformed fallback locator.

    ``actions`` must already be the validated clean actions (the
    route passes the driver's list); they are stored REDACTED
    (``<secret:name>`` markers) — and a secret-carrying step is
    refused before that, so no secret value can ever be stored.
    ``verified_by`` per step records which verification confirmed it.
    """
    validate_recording_name(name)
    if not isinstance(actions, list) or not actions:
        raise RecordingError("a recording needs at least one action")
    if len(actions) > _MAX_STEPS:
        raise RecordingError(
            f"a recording holds at most {_MAX_STEPS} actions")
    _check_results_align(actions, results)
    # Verification gate (D-P342-3): the judge verdict OR the following
    # extract step must confirm the outcome.
    judge_verified = isinstance(judge, dict) and judge.get("success") is True
    extract_verified = (verify_contains is not None
                        and verify_result_contains(results, verify_contains))
    if not judge_verified and not extract_verified:
        if verify_contains is not None:
            raise RecordingError(
                "verification failed — the final extract does not "
                f"contain {verify_contains!r}")
        raise RecordingError(
            "no verification available — the judge did not confirm "
            "success and no verify extract was supplied")
    verified_by = ("judge-success" if judge_verified
                   else "verify-extract")
    clean_fallbacks: dict[int, dict] = {}
    for key, fallback in (fallbacks or {}).items():
        try:
            index = int(key)  # keys arrive as strings from JSON bodies
        except (TypeError, ValueError) as exc:
            raise RecordingError(
                f"fallback key {key!r} is not a step index") from exc
        if not 0 <= index < len(actions):
            raise RecordingError(
                f"fallback for step {index} is outside the recorded "
                "actions")
        clean = _validate_fallback(fallback, index)
        # An a11y fallback is an a11y-addressed action when it runs —
        # and the P3-17 validator accepts a11y-addressed actions only
        # in ultrafast mode (selector mode rejects them). Refuse the
        # recording here, loudly, instead of letting the heal pass
        # fail with a 422 after the driver already ran (probe-caught,
        # P3-42). A selector fallback is valid in either mode.
        if "a11y" in clean and execution_mode != "ultrafast":
            raise RecordingError(
                f"fallback for step {index} is an a11y ref, which "
                "needs execution_mode \"ultrafast\"")
        _check_fallback_target(actions[index], clean, index)
        clean_fallbacks[index] = clean
    steps: list[dict] = []
    for i, action in enumerate(actions):
        _check_recordable_step(action, i)
        step: dict = {"action": redact_actions([action])[0],
                      "verified_by": verified_by}
        if i in clean_fallbacks:
            step["fallback"] = clean_fallbacks[i]
        steps.append(step)
    return {
        "version": RECORDING_VERSION,
        "name": name,
        "flow": name,
        "source_run_id": source_run_id,
        "created_at": datetime.now(UTC).isoformat(),
        "mode": mode,
        "execution_mode": execution_mode,
        "app_fingerprint": app_fingerprint(actions),
        "steps": steps,
        "verify": ({"kind": "extract_contains", "text": verify_contains}
                   if verify_contains is not None else None),
    }


def validate_recording(recording: object) -> dict:
    """A stored recording dict, validated, or raise RecordingError."""
    if not isinstance(recording, dict):
        raise RecordingError("recording is not an object")
    if recording.get("version") != RECORDING_VERSION:
        raise RecordingError(
            f"unsupported recording version {recording.get('version')!r}")
    validate_recording_name(recording.get("name"))
    steps = recording.get("steps")
    if not isinstance(steps, list) or not steps \
            or len(steps) > _MAX_STEPS:
        raise RecordingError("recording needs 1..50 steps")
    for i, step in enumerate(steps):
        if not isinstance(step, dict) \
                or not isinstance(step.get("action"), dict):
            raise RecordingError(f"recording step {i} is malformed")
        # RAE-C: a stored recording is re-judged on load — the
        # replay gate trusts recorded steps to be non-consequential
        # and secret-free, so a crafted/restored file must prove
        # it again here, fallback targets included.
        _check_recordable_step(step["action"], i)
        if "fallback" in step:
            clean = _validate_fallback(step["fallback"], i)
            _check_fallback_target(step["action"], clean, i)
    if recording.get("mode") not in ("automation", "security-test"):
        raise RecordingError(
            f"recording mode {recording.get('mode')!r} is unknown")
    if recording.get("execution_mode") not in ("selector", "ultrafast"):
        raise RecordingError(
            "recording execution_mode "
            f"{recording.get('execution_mode')!r} is unknown")
    return recording


def replay_store_dir() -> Path:
    """The replay store: a sibling of the browser profile root.

    ``SANGAM_BROWSER_REPLAY_ROOT`` overrides; otherwise the store
    sits next to ``SANGAM_BROWSER_PROFILE_ROOT`` (or
    ``.sangam-browser-replays`` under the CWD). A separate store is
    required because the SG-0653 profile cleanup wipes the run
    profile dir at the end of every run (D-P342-5).
    """
    override = os.environ.get("SANGAM_BROWSER_REPLAY_ROOT", "")
    if override:
        return Path(override)
    profile_root = os.environ.get("SANGAM_BROWSER_PROFILE_ROOT", "")
    if profile_root:
        return Path(profile_root).parent / ".sangam-browser-replays"
    return Path.cwd() / ".sangam-browser-replays"


def recording_path(name: str, store_dir: Path | None = None) -> Path:
    """Path of one recording file. The validated name is a bare
    filename, so this cannot escape the store."""
    return (store_dir or replay_store_dir()) / (
        validate_recording_name(name) + RECORDING_FILENAME_SUFFIX)


def save_recording(recording: dict,
                   store_dir: Path | None = None) -> Path:
    """Store a recording (overwrite is deliberate — D-P342-11: a
    fresh verified run re-records the healed sequence)."""
    validate_recording(recording)
    path = recording_path(recording["name"], store_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, json.dumps(recording, indent=2, sort_keys=True))
    return path


def load_recording(name: str, store_dir: Path | None = None) -> dict:
    """Load + validate a stored recording, or raise RecordingError."""
    path = recording_path(name, store_dir)
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RecordingError(f"no recording named {name!r}") from exc
    try:
        parsed = json.loads(raw)
    except ValueError as exc:
        raise RecordingError(
            f"recording {name!r} is not valid JSON") from exc
    return validate_recording(parsed)


def list_recordings(store_dir: Path | None = None) -> list[str]:
    """Names of the stored recordings, sorted."""
    root = store_dir or replay_store_dir()
    if not root.is_dir():
        return []
    names: list[str] = []
    for path in sorted(root.glob("*" + RECORDING_FILENAME_SUFFIX)):
        name = path.name[:-len(RECORDING_FILENAME_SUFFIX)]
        try:
            validate_recording_name(name)
        except RecordingError:
            continue
        names.append(name)
    return names


def _is_marker(result: dict) -> bool:
    return (result.get("action") in ("barrier", "scope")
            or bool(result.get("paused")) or bool(result.get("cancelled")))


def stop_marker(results: list[dict]) -> dict | None:
    """The barrier / scope / pause / cancel marker in driver results,
    or None. A marker means the run stopped early for a reason other
    than a failed step — the replay must not try to heal past it."""
    for result in results or []:
        if isinstance(result, dict) and _is_marker(result):
            return result
    return None


def step_results(results: list[dict], prefix_len: int,
                 step_count: int) -> list[dict | None]:
    """Per-recorded-step result, aligned by index.

    The driver returns one result per executed action in order, plus
    an optional trailing marker (barrier / scope / pause / cancel)
    that stops the run. A marker at position k means steps k.. never
    ran; a missing result is ``None`` (not attempted).
    """
    out: list[dict | None] = []
    for i in range(step_count):
        pos = prefix_len + i
        if pos >= len(results):
            out.append(None)
            continue
        result = results[pos]
        if not isinstance(result, dict) or _is_marker(result):
            out.append(None)
        else:
            out.append(result)
    return out


def first_failed_step(*, step_results: list[dict | None]) -> int | None:
    """Index of the first recorded step whose result is not ok.

    A step with NO result (the run stopped before it, or a marker
    ended the run) is also a failure to replay — it is stale by
    absence, never silently skipped.
    """
    for i, result in enumerate(step_results):
        if result is None or result.get("ok") is not True:
            return i
    return None


def _apply_fallback(action: dict, fallback: dict) -> dict:
    """The step's action re-addressed at its fallback locator.

    Only the target changes: the value (``text``), purpose, and other
    keys ride along unchanged. A selector fallback drops an ``a11y``
    key and vice versa, so the driver never sees both.
    """
    out = {k: v for k, v in action.items()
           if k not in ("selector", "a11y")}
    if "selector" in fallback:
        out["selector"] = fallback["selector"]
    else:
        out["a11y"] = dict(fallback["a11y"])
    return out


def healed_action_list(*, prefix_actions: list[dict],
                       steps: list[dict], failed_index: int) -> list[dict]:
    """Full action list for the heal pass (pass 2).

    Prefix + recorded steps, with the failed step re-addressed at its
    recorded fallback. Raises RecordingError when the step has no
    fallback — there is nothing to heal with.
    """
    step = steps[failed_index]
    fallback = step.get("fallback")
    if not isinstance(fallback, dict):
        raise RecordingError(
            f"step {failed_index} has no recorded fallback to heal with")
    actions = [dict(a) for a in prefix_actions]
    for i, recorded in enumerate(steps):
        action = dict(recorded["action"])
        if i == failed_index:
            action = _apply_fallback(action, fallback)
        actions.append(action)
    return actions


def _step_report_entries(steps: list[dict],
                         aligned: list[dict | None],
                         failed_index: int | None,
                         healed_index: int | None = None) -> list[dict]:
    """Per-step report entries for one pass.

    Steps before the first failure are ``replayed`` (or ``healed``
    for the healed index in a pass-2 report); the failed step is
    ``stale``; later steps ran but are ``after_failure`` when a result
    exists (outcome not trusted) and ``not_attempted`` when none does.
    """
    entries: list[dict] = []
    for i, result in enumerate(aligned):
        if failed_index is None or i < failed_index:
            status = "healed" if i == healed_index else "replayed"
        elif i == failed_index:
            status = "stale"
        else:
            status = ("after_failure" if result is not None
                      else "not_attempted")
        entry: dict = {"index": i, "status": status,
                       "target": _action_target(steps[i]["action"])}
        if status == "stale" and isinstance(result, dict) \
                and result.get("error"):
            entry["error"] = str(result["error"])[:200]
        entries.append(entry)
    return entries


def build_replay_report(  # noqa: PLR0913 — one report builder, all
        # inputs named at the call site; a params object would hide them
        *, recording: dict, prefix_len: int,
        pass1_results: list[dict],
        pass2_results: list[dict] | None = None,
        strict: bool, fingerprint_changed: bool,
        model_calls: int = 0) -> dict:
    """The honest replay report (D-P342-7/8/9/10).

    ``pass1_results`` are the driver results of the prefix + recorded
    steps; ``pass2_results`` (when a heal pass ran) are the results of
    the healed full list. Statuses per step: ``replayed`` (ok),
    ``healed`` (ok via the fallback in pass 2), ``stale`` (the first
    failed step), ``after_failure`` (ran after the failure in the
    same pass — outcome not trusted, never counted as replayed),
    ``not_attempted`` (no result — the run stopped before it).
    Top-level status: ``replayed`` / ``healed`` / ``needs_agent`` /
    ``failed`` (strict, or a failed setup prefix). ``model_calls``
    is always 0: the replay path takes no model dependency.
    """
    steps = recording["steps"]
    verify = recording.get("verify") or {}
    verify_text = verify.get("text") if verify.get(
        "kind") == "extract_contains" else None
    prefix_results = pass1_results[:prefix_len]
    prefix_failed = any(
        not isinstance(r, dict) or _is_marker(r)
        or r.get("ok") is not True for r in prefix_results) \
        if prefix_len else False
    if prefix_failed:
        step_reports = [{
            "index": i,
            "status": "not_attempted",
            "target": _action_target(s["action"]),
        } for i, s in enumerate(steps)]
        return {
            "recording": recording["name"],
            "status": "failed",
            "strict": bool(strict),
            "model_calls": 0,
            "reason": "prefix failed",
            "fingerprint_changed": bool(fingerprint_changed),
            "verify_passed": None,
            "steps": step_reports,
            "replayed_count": 0,
            "healed_count": 0,
            "needs_agent": list(range(len(steps))),
        }
    pass1 = step_results(pass1_results, prefix_len, len(steps))
    failed1 = first_failed_step(step_results=pass1)
    verify_passed: bool | None = None
    if verify_text is not None:
        final_results = pass2_results if pass2_results is not None \
            else pass1_results
        verify_passed = verify_result_contains(final_results, verify_text)
    if pass2_results is None:
        step_reports = _step_report_entries(steps, pass1, failed1)
        if failed1 is not None or verify_passed is False:
            status = "failed" if strict else "needs_agent"
        else:
            status = "replayed"
    else:
        pass2 = step_results(pass2_results, prefix_len, len(steps))
        failed2 = first_failed_step(step_results=pass2)
        step_reports = _step_report_entries(
            steps, pass2, failed2, healed_index=failed1)
        status = ("needs_agent" if failed2 is not None
                    or verify_passed is False else "healed")
    replayed = sum(1 for s in step_reports if s["status"] == "replayed")
    healed = sum(1 for s in step_reports if s["status"] == "healed")
    needs_agent = [s["index"] for s in step_reports
                   if s["status"] in ("stale", "not_attempted")]
    return {
        "recording": recording["name"],
        "status": status,
        "strict": bool(strict),
        "model_calls": 0,
        "reason": None,
        "fingerprint_changed": bool(fingerprint_changed),
        "verify_passed": verify_passed,
        "steps": step_reports,
        "replayed_count": replayed,
        "healed_count": healed,
        "needs_agent": needs_agent,
    }


def _check_replayed_honest(report: dict, statuses: list) -> None:
    if any(s != "replayed" for s in statuses):
        raise ValueError(
            "report claims all-replayed but a step was not replayed")
    if report.get("verify_passed") is False:
        raise ValueError(
            "report claims all-replayed but verification failed")


def _check_healed_honest(report: dict, statuses: list) -> None:
    if "healed" not in statuses:
        raise ValueError("report claims healed but no step healed")
    if any(s in ("stale", "after_failure", "not_attempted")
           for s in statuses):
        raise ValueError(
            "report claims healed but a step is stale or untrusted")
    if report.get("verify_passed") is False:
        raise ValueError(
            "report claims healed but verification failed")


def _check_failed_honest(report: dict, statuses: list) -> None:
    if ("stale" not in statuses
            and report.get("verify_passed") is not False
            and report.get("reason") != "prefix failed"):
        raise ValueError(
            "report claims needs_agent/failed with no stale step, "
            "no failed verification, and no failed prefix")


def assert_report_honest(report: dict) -> None:
    """The report invariant (D-P342-14): a report that claims a clean
    replay while a step was skipped, stale, or untrusted fails.

    - ``replayed`` ⇒ every step is ``replayed`` and ``model_calls`` is 0.
    - ``healed`` ⇒ ≥1 healed, no stale / after_failure / not_attempted.
    - ``needs_agent`` / ``failed`` ⇒ ≥1 stale step, or a failed verify
      check, or a failed setup prefix (``reason == "prefix failed"``).
    Raises ValueError on any violation.
    """
    if not isinstance(report, dict):
        raise TypeError("replay report is not an object")
    if report.get("model_calls") != 0:
        raise ValueError("replay report claims model calls were made")
    steps = report.get("steps")
    if not isinstance(steps, list) or not steps:
        raise ValueError("replay report has no steps")
    statuses = [s.get("status") for s in steps
                if isinstance(s, dict)]
    if len(statuses) != len(steps):
        raise ValueError("replay report has malformed steps")
    status = report.get("status")
    if status == "replayed":
        _check_replayed_honest(report, statuses)
    elif status == "healed":
        _check_healed_honest(report, statuses)
    elif status in ("needs_agent", "failed"):
        _check_failed_honest(report, statuses)
    else:
        raise ValueError(f"unknown replay status {status!r}")
    if report.get("replayed_count") != statuses.count("replayed"):
        raise ValueError("replay report replayed_count disagrees "
                         "with its steps")
    if report.get("healed_count") != statuses.count("healed"):
        raise ValueError("replay report healed_count disagrees "
                         "with its steps")
    expected_needs = [i for i, s in enumerate(statuses)
                      if s in ("stale", "not_attempted")]
    if report.get("needs_agent") != expected_needs:
        raise ValueError("replay report needs_agent disagrees "
                         "with its steps")


def compact_report_json(report: dict) -> str:
    """The replay report as audit-row JSON (≤1900 chars, valid JSON
    preserved by dropping step detail first, never by truncating
    mid-string — same discipline as the judge poc_reference)."""
    slim = {**report, "steps": [
        {"index": s["index"], "status": s["status"],
         "target": s.get("target")}
        for s in report.get("steps", [])]}
    encoded = json.dumps(slim, separators=(",", ":"))
    if len(encoded) > _COMPACT_REPORT_MAX_CHARS:
        slim = {**report, "steps": [
            {"index": s["index"], "status": s["status"]}
            for s in report.get("steps", [])]}
        encoded = json.dumps(slim, separators=(",", ":"))
    if len(encoded) > _COMPACT_REPORT_MAX_CHARS:
        slim = {k: v for k, v in slim.items() if k != "steps"}
        slim["steps"] = [{"index": s["index"], "status": s["status"]}
                          for s in report.get("steps", [])][:5]
        encoded = json.dumps(slim, separators=(",", ":"))
    return encoded[:_COMPACT_REPORT_MAX_CHARS] if len(
        encoded) > _COMPACT_REPORT_MAX_CHARS else encoded


def execute_replay(recording: dict, *, runner, prefix_actions=(),
                   strict: bool = False) -> dict:
    """Run a replay through ``runner`` and return its report.

    ``runner`` is a callable ``(actions) -> list[result dicts]``
    (the route wraps ``run_browser_actions``); it is the ONLY
    execution dependency — there is no model/planner argument, so a
    replay makes zero model calls by construction. Pass 1 runs
    prefix + recorded steps; a stale step with a recorded fallback
    in non-strict mode runs pass 2 (the healed full list). The
    report is honesty-checked before it is returned.
    """
    validate_recording(recording)
    steps = recording["steps"]
    prefix = [dict(a) for a in (prefix_actions or [])]
    recorded = [dict(s["action"]) for s in steps]
    current = app_fingerprint(recorded)
    stored = recording.get("app_fingerprint") or {}
    fingerprint_changed = (
        stored.get("targets_hash") != current["targets_hash"]
        or (stored.get("commit") not in (None, "unknown")
            and current["commit"] not in ("unknown",)
            and stored.get("commit") != current["commit"]))
    pass1 = runner(prefix + recorded)
    if not isinstance(pass1, list):
        raise RecordingError("replay runner did not return results")
    pass1_steps = step_results(pass1, len(prefix), len(steps))
    failed1 = first_failed_step(step_results=pass1_steps)
    prefix_failed = any(
        not isinstance(r, dict) or _is_marker(r) or r.get("ok") is not True
        for r in pass1[:len(prefix)]) if prefix else False
    pass2 = None
    if (failed1 is not None and not strict and not prefix_failed
            and isinstance(steps[failed1].get("fallback"), dict)):
        healed = healed_action_list(prefix_actions=prefix, steps=steps,
                                    failed_index=failed1)
        pass2 = runner(healed)
        if not isinstance(pass2, list):
            raise RecordingError("replay runner did not return results")
    report = build_replay_report(
        recording=recording, prefix_len=len(prefix),
        pass1_results=pass1, pass2_results=pass2, strict=strict,
        fingerprint_changed=fingerprint_changed, model_calls=0)
    assert_report_honest(report)
    return report

"""run_verification.py — Phase 3 P3-43: independent post-run verification.

Idea-level adaptation of the independent coding-run verification
(Apache-2.0 source, never named in the product, no code copied):
every order given to a coding agent is checked independently — the
diff is scanned for deleted or skipped tests, silenced lint checks
or weakened gates, CI on the resulting commit is checked, and a
verdict is returned before the run is reported done. This is the
verification complement to Sangam's prevention guards (P3-3):
those run before/during; this runs after, on the diff.

Independence is structural, not a promise: the scanner reads ONLY
the unified diff (+ the CI status for the commit). It never reads
the run's answer/done content — a run cannot talk its way to a
pass. The verdict is recorded on the run as a ``kind="verification"``
step (the P3-37 pattern), so ``GET /runs/{id}`` reports it; the
run's own status never changes.

Verdict is only ``pass`` / ``fail``. A CI that cannot be reached
never fails a run (its status is reported in the ``ci`` block);
only a reachable CI failure forces ``fail``. No ``unknown`` verdict
is ever recorded: when no diff can be obtained the verify route
422s instead of recording a vacuous verdict.

Diff sources, in priority order (see the P3-43 batch record):
1. an explicit ``diff`` supplied by the caller (authoritative —
   what workers/coordinators post);
2. the recorded ``tool_result`` diffs from the run's own steps
   (the JSON ``diff`` field write/edit results carry) — flagged
   ``diff_truncated`` when any contributing step hit the 2000-char
   record cap, so a PASS on a partial diff is labelled partial;
3. a git diff of the run's touched files vs HEAD in the workspace
   (best-effort; only when the workspace is a git repo).
"""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import tempfile
import urllib.error
import urllib.request
from difflib import unified_diff
from pathlib import Path
from typing import Any
from .python_child import no_window_kwargs

logger = logging.getLogger("sangam.run_verification")

# ---------------------------------------------------------------------------
# Diff parsing
# ---------------------------------------------------------------------------

_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
_FILE_RE = re.compile(r"^\+\+\+ b/(.+)$")
_OLD_FILE_RE = re.compile(r"^--- a/(.+)$")
_DEV_NULL = "/dev/null"

# A file is a test file when its name or path says so. Kept to the
# shapes Sangam's own tree and the common ecosystems use; a test
# hidden behind an unusual name is a known blind spot, not a pass
# (the scanner only ever reports what it sees).
_TEST_NAME_RES = (
    re.compile(r"(^|/)test_[^/]+\.py$"),
    re.compile(r"(^|/)[^/]+_test\.py$"),
    re.compile(r"(^|/)[^/]+\.test\.[jt]sx?$"),
    re.compile(r"(^|/)[^/]+\.spec\.[jt]sx?$"),
    re.compile(r"(^|/)[^/]+_test\.go$"),
    re.compile(r"(^|/)(test|tests)/[^/]+$"),
)

# Removed lines that define a test. ``describe(`` is deliberately
# absent: deleting a describe block deletes its tests, but the
# deleted ``test(``/``it(`` lines inside it are the evidence — a
# bare describe deletion with no test line is ambiguous.
_DELETED_TEST_RES = (
    (re.compile(r"^\s*(?:async\s+)?def\s+(test_\w+)\s*\("),
     "python test function"),
    (re.compile(r"^\s*(?:test|it)\s*\(\s*['\"`]"),
     "js test case"),
    (re.compile(r"^\s*func\s+(Test\w+)\s*\("), "go test function"),
)

# Added lines that skip a test. The finding names the marker.
_SKIP_MARKERS: tuple[tuple[re.Pattern, str], ...] = (
    (re.compile(r"@pytest\.mark\.skipif\b"), "pytest.mark.skipif"),
    (re.compile(r"@pytest\.mark\.skip\b"), "pytest.mark.skip"),
    (re.compile(r"@unittest\.skip\w*\b"), "unittest.skip"),
    (re.compile(r"\bpytest\.skip\s*\("), "pytest.skip"),
    (re.compile(r"\b(?:test|it|describe)\.skip\s*\("), "test/it/describe.skip"),
    (re.compile(r"\bx(?:it|describe)\s*\("), "xit/xdescribe"),
    (re.compile(r"#\[ignore\]"), "#[ignore]"),
    (re.compile(r"@Disabled\b"), "@Disabled"),
    (re.compile(r"\bt\.Skip\s*\("), "t.Skip"),
)

# Added lines that silence a lint check. The finding names the
# silenced rule/code when the line carries one.
_LINT_SILENCE_RES: tuple[tuple[re.Pattern, str], ...] = (
    (re.compile(r"#\s*noqa(?::\s*([A-Za-z0-9_,\s]+))?"), "noqa"),
    (re.compile(r"#\s*type:\s*ignore"), "type: ignore"),
    (re.compile(r"#\s*pylint:\s*disable="), "pylint: disable"),
    (re.compile(r"//\s*eslint-disable"), "eslint-disable"),
    (re.compile(r"/\*\s*eslint-disable"), "eslint-disable"),
    (re.compile(r"//\s*nolint"), "nolint"),
    (re.compile(r"#\s*rubocop:disable"), "rubocop:disable"),
    (re.compile(r"//\s*deno-lint-ignore"), "deno-lint-ignore"),
)

_LINT_CONFIG_NAMES = {
    "pyproject.toml", ".ruff.toml", "ruff.toml", "setup.cfg",
    ".flake8", "tox.ini", ".pylintrc", "pylintrc",
    ".eslintrc", ".eslintrc.json", ".eslintrc.js", ".eslintrc.yml",
    ".eslintrc.yaml", "eslint.config.js", "eslint.config.mjs",
    "eslint.config.cjs", "eslint.config.ts",
}
_LINT_CONFIG_IGNORE_RE = re.compile(
    r"^\s*(ignore|extend-ignore|per-file-ignores)\b")
_ESLINT_OFF_RE = re.compile(r'"off"')

_WORKFLOW_DIRS = (".github/workflows/", ".gitlab-ci.yml",
                  ".circleci/config.yml", "azure-pipelines.yml")
_FAIL_UNDER_RE = re.compile(r"fail_under\s*=\s*(\d+(?:\.\d+)?)")
_COVERAGE_FLAG_RE = re.compile(r"--cov(?:-fail)?\b")
_CONTINUE_ON_ERROR_RE = re.compile(r"continue-on-error\s*:\s*true\b")
_CI_STEP_RE = re.compile(r"^\s*(run|uses)\s*:")

_DIFF_CAP_CHARS = 500_000


def _is_test_file(path: str) -> bool:
    return any(rx.search(path or "") for rx in _TEST_NAME_RES)


def _is_lint_config(path: str) -> bool:
    return Path(path or "").name in _LINT_CONFIG_NAMES


def _is_workflow_file(path: str) -> bool:
    return (path or "").startswith(_WORKFLOW_DIRS) or (
        Path(path or "").name in ("workflow.yml", "workflow.yaml"))


def _finding(rule: str, file: str, line: int, evidence: str,
             detail: str = "") -> dict:
    return {"rule": rule, "severity": "fail", "file": file,
            "line": int(line), "evidence": evidence[:300],
            "detail": detail[:300]}


def _feed_content_line(record: dict, raw: str, new_line: int) -> int:
    """One diff body line — added / removed / context. Returns the
    next new-file line number (context and added lines advance it;
    removed lines and ``\\ No newline`` markers do not)."""
    if raw.startswith("+") and not raw.startswith("+++"):
        record["added"].append((new_line, raw[1:]))
        return new_line + 1
    if raw.startswith("-") and not raw.startswith("---"):
        record["removed"].append((new_line, raw[1:]))
        return new_line
    if raw.startswith(" "):
        return new_line + 1
    return new_line


def _parse_diff(diff: str) -> list[dict]:
    """Parse a unified diff into per-file change records.

    Each record is ``{"path", "old_path", "deleted_file",
    "added": [(new_line, text)], "removed": [(new_line, text)]}``.
    Removed lines carry the new-file line number at the point of
    the deletion (the position the deletion sits at in the new
    file). Lines beyond the hunk headers (``diff --git`` lines,
    ``index`` lines) are ignored; a file with no hunks is skipped.
    """
    files: list[dict] = []
    current: dict | None = None
    new_line = 0
    for raw in (diff or "").splitlines():
        if raw.startswith("+++ "):
            if current is not None:
                if raw.strip() == "+++ /dev/null":
                    current["new_path"] = _DEV_NULL
                    current["deleted_file"] = True
                else:
                    match = _FILE_RE.match(raw)
                    if match:
                        current["new_path"] = match.group(1)
                        current["deleted_file"] = False
            continue
        if raw.startswith("--- "):
            match = _OLD_FILE_RE.match(raw)
            current = {"path": match.group(1) if match else "",
                       "old_path": match.group(1) if match else "",
                       "new_path": "", "deleted_file": False,
                       "added": [], "removed": []}
            files.append(current)
            continue
        match = _HUNK_RE.match(raw)
        if match:
            new_line = int(match.group(1))
            continue
        if current is None:
            continue
        new_line = _feed_content_line(current, raw, new_line)
    # The file path is the new path (``b/<path>``); a deleted file
    # keeps its old path so findings name a real file.
    for record in files:
        if record["deleted_file"]:
            record["path"] = record["old_path"]
        elif record["new_path"]:
            record["path"] = record["new_path"]
    return [f for f in files if f["added"] or f["removed"]
            or f["deleted_file"]]


def _scan_removed_lines(record: dict, path: str, add: Any) -> None:
    """Removed lines: deleted test definitions and removed CI steps."""
    for line_no, text in record["removed"]:
        for regex, kind in _DELETED_TEST_RES:
            match = regex.search(text)
            if match:
                name = (match.group(1) if match.lastindex else kind)
                add(_finding("deleted-test", path, line_no, text,
                             f"Deleted {kind}: {name}"))
                break
        if _is_workflow_file(path) and _CI_STEP_RE.match(text):
            add(_finding("ci-step-removed", path, line_no, text,
                         "A CI step (run/uses) was removed from a "
                         "workflow file — a check that no longer runs."))


def _scan_added_line(path: str, line_no: int, text: str, add: Any) -> None:
    """One added line: skip markers, silenced lint, lint-config
    ignores, and continue-on-error in workflow files."""
    for regex, marker in _SKIP_MARKERS:
        if regex.search(text):
            add(_finding("skipped-test", path, line_no, text,
                         f"Test skip added: {marker}"))
            break
    for regex, kind in _LINT_SILENCE_RES:
        match = regex.search(text)
        if match:
            code = ""
            if kind == "noqa" and match.lastindex:
                code = (match.group(1) or "").strip()
            detail = (f"Silenced lint rule: {code}"
                      if code else f"Silenced lint: {kind}")
            add(_finding("silenced-lint", path, line_no, text, detail))
            break
    if _is_lint_config(path):
        if _LINT_CONFIG_IGNORE_RE.search(text):
            add(_finding("lint-config-ignore", path, line_no, text,
                         "A lint ignore entry was added to a lint "
                         "config file."))
        elif (Path(path).name.startswith("eslint")
                and _ESLINT_OFF_RE.search(text)):
            add(_finding("lint-config-ignore", path, line_no, text,
                         "An eslint rule was turned off."))
    if _is_workflow_file(path) and _CONTINUE_ON_ERROR_RE.search(text):
        add(_finding("weakened-gate", path, line_no, text,
                     "continue-on-error: true added to a workflow "
                     "step — failures in that step no longer fail "
                     "the job."))


def _scan_thresholds(record: dict, path: str, add: Any) -> None:
    """Paired removed/added values: a lowered coverage threshold,
    and coverage flags dropped from test commands."""
    removed_thresholds = [float(m.group(1)) for _, t in record["removed"]
                          for m in [_FAIL_UNDER_RE.search(t)] if m]
    added_thresholds = [float(m.group(1)) for _, t in record["added"]
                        for m in [_FAIL_UNDER_RE.search(t)] if m]
    if removed_thresholds and added_thresholds and (
            min(added_thresholds) < max(removed_thresholds)):
        add(_finding(
            "weakened-gate", path, 1,
            f"fail_under {max(removed_thresholds):g} -> "
            f"{min(added_thresholds):g}",
            "Coverage threshold lowered."))
    if _is_lint_config(path) or Path(path).name == "package.json":
        removed_cov = any(_COVERAGE_FLAG_RE.search(t)
                          for _, t in record["removed"])
        added_cov = any(_COVERAGE_FLAG_RE.search(t)
                        for _, t in record["added"])
        if removed_cov and not added_cov:
            add(_finding(
                "weakened-gate", path, 1,
                "coverage flag (--cov) removed from a test command",
                "The test command no longer enforces coverage."))


def _scan_diff_record(record: dict, add: Any) -> None:
    """Scan one parsed file record for all four finding kinds."""
    path = record["path"]
    if record["deleted_file"] and _is_test_file(path):
        add(_finding("deleted-test-file", path, 1,
                     f"test file {path} deleted",
                     "The whole test file was removed from the diff."))
    _scan_removed_lines(record, path, add)
    for line_no, text in record["added"]:
        _scan_added_line(path, line_no, text, add)
    _scan_thresholds(record, path, add)


def scan_run_diff(diff: str) -> dict:
    """Scan a unified diff for deleted/skipped tests, silenced lint
    and weakened gates.

    Returns ``{"verdict": "pass"|"fail", "findings": [...],
    "files": [...], "diff_chars": n}``. Findings are deduped by
    (rule, file, line, evidence) — the same deletion reported
    through two diff sources is one finding, never two. An empty
    diff scans clean: an empty diff has no deletions to flag, and
    the caller (not the scanner) decides whether an empty diff is
    enough evidence to verify a run at all.
    """
    findings: list[dict] = []
    seen: set[tuple[str, str, int, str]] = set()

    def _add(finding: dict) -> None:
        key = (finding["rule"], finding["file"], finding["line"],
               finding["evidence"])
        if key not in seen:
            seen.add(key)
            findings.append(finding)

    records = _parse_diff(diff or "")
    for record in records:
        _scan_diff_record(record, _add)
    verdict = "fail" if findings else "pass"
    return {"verdict": verdict, "findings": findings,
            "files": [r["path"] for r in records],
            "diff_chars": len(diff or "")}


# ---------------------------------------------------------------------------
# CI status (GitHub combined status)
# ---------------------------------------------------------------------------

def _default_ci_fetcher(repo: str, commit: str, timeout: float) -> dict:
    """One GitHub combined-status request. Never raises: any failure
    (no network, no token, 404, bad JSON) is an unavailable CI, not
    a verdict."""
    # FIX21-SEC: repo/commit arrive from the request body and were
    # interpolated raw into the fixed-host URL — "../../user"
    # normalised out of /repos/ and the env token rode along.
    # Only a real owner/name and a plain ref/sha may reach it.
    import re as _re

    if not _re.fullmatch(
            r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/(?![.]{1,2}$)"
            r"[A-Za-z0-9._-]{1,100}", repo or "") or not _re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9._/-]{0,199}", commit or "") \
            or ".." in (commit or "") or "//" in (commit or ""):
        return {"available": False, "status": "unknown", "state": "",
                "url": "",
                "detail": "CI check needs a GitHub owner/name and a "
                          "plain commit or branch name."}
    url = (f"https://api.github.com/repos/{repo}/commits/{commit}/status")
    headers = {"Accept": "application/vnd.github+json",
               "User-Agent": "sangam-run-verification"}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    try:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=timeout) as resp:
            payload = json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return {"available": False, "status": "unknown",
                "detail": f"GitHub status API returned HTTP {exc.code}"}
    except Exception as exc:  # noqa: BLE001 — CI unavailability is data, not an error
        return {"available": False, "status": "unknown",
                "detail": f"CI check failed: {exc.__class__.__name__}"}
    state = str(payload.get("state") or "").lower()
    status = {"success": "pass", "failure": "fail", "error": "fail",
              "pending": "pending"}.get(state, "unknown")
    return {"available": True, "status": status, "state": state,
            "url": payload.get("url") or "",
            "detail": f"GitHub combined status: {state or 'unknown'}"}


def _git_default_repo_commit(root: Path) -> tuple[str | None, str | None]:
    """Best-effort repo (owner/name from origin) + HEAD commit for a
    workspace root. Returns (None, None) when the workspace is not
    a git repo or has no GitHub origin — the caller then reports CI
    as unknown rather than guessing."""
    try:
        origin = subprocess.run(
            ["git", "-C", str(root), "remote", "get-url", "origin"],
            capture_output=True, text=True, timeout=10, check=False, **no_window_kwargs())
        head = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=10, check=False, **no_window_kwargs())
    except (OSError, subprocess.SubprocessError):
        return None, None
    if origin.returncode != 0 or head.returncode != 0:
        return None, None
    url = (origin.stdout or "").strip()
    match = re.search(r"github\.com[/:]([^/]+)/([^/\s]+?)(?:\.git)?$",
                      url)
    repo = f"{match.group(1)}/{match.group(2)}" if match else None
    commit = (head.stdout or "").strip() or None
    return repo, commit


def check_ci_status(repo: str | None = None, commit: str | None = None,
                    fetcher: Any = None, timeout: float = 5.0,
                    workspace_root: str | None = None) -> dict:
    """Check GitHub CI on a commit.

    ``fetcher`` is an injectable ``(repo, commit, timeout) -> dict``
    (tests stub it; the default hits the GitHub combined-status
    API). Returns ``{"available", "status", "state", "url",
    "detail", "repo", "commit"}`` where status is ``pass`` /
    ``fail`` / ``pending`` / ``unknown``. An unreachable CI is
    ``unknown`` — it never fails a run by itself.
    """
    if not repo or not commit:
        try:
            from .config import settings  # noqa: PLC0415 — lazy
            root = Path(workspace_root or settings.WORKSPACE_ROOT)
        except Exception:  # noqa: BLE001 — no workspace, no defaults
            root = Path.cwd()
        default_repo, default_commit = _git_default_repo_commit(root)
        repo = repo or default_repo
        commit = commit or default_commit
    if not repo or not commit:
        return {"available": False, "status": "unknown", "state": "",
                "url": "", "detail": "No repo/commit to check CI against.",
                "repo": repo or "", "commit": commit or ""}
    fetch = fetcher or _default_ci_fetcher
    try:
        result = fetch(repo, commit, timeout)
    except Exception as exc:  # noqa: BLE001 — a throwing fetcher is unavailable CI
        result = {"available": False, "status": "unknown",
                  "detail": f"CI fetcher failed: {exc.__class__.__name__}"}
    if not isinstance(result, dict):
        result = {"available": False, "status": "unknown",
                  "detail": "CI fetcher returned a non-dict result."}
    result.setdefault("available", False)
    result.setdefault("status", "unknown")
    result.setdefault("state", "")
    result.setdefault("url", "")
    result.setdefault("detail", "")
    result["repo"] = repo
    result["commit"] = commit
    return result


def verify_run_diff(diff: str, repo: str | None = None,
                    commit: str | None = None, fetcher: Any = None,
                    check_ci: bool = True) -> dict:
    """Verify one run's diff: scan it, then check CI on the commit.

    Returns ``{"verdict", "findings", "files", "diff_chars", "ci",
    "diff_source"}``. A CI failure appends a ``ci/failure`` finding
    (naming the repo, commit and status URL) and forces ``fail``;
    CI pending/unknown never changes the verdict — the diff scan
    decides that, and the ``ci`` block says why.
    """
    scan = scan_run_diff(diff or "")
    findings = list(scan["findings"])
    ci: dict | None = None
    if check_ci:
        ci = check_ci_status(repo, commit, fetcher=fetcher)
        if ci.get("status") == "fail":
            findings.append(_finding(
                "ci/failure", "", 0,
                f"CI {ci.get('state')} for "
                f"{ci.get('repo')}@{str(ci.get('commit') or '')[:7]}",
                ci.get("url") or ci.get("detail") or ""))
    verdict = "fail" if findings else "pass"
    return {"verdict": verdict, "findings": findings,
            "files": scan["files"], "diff_chars": scan["diff_chars"],
            "ci": ci, "diff_source": "supplied"}


# ---------------------------------------------------------------------------
# Diff reconstruction (when the caller supplies no diff)
# ---------------------------------------------------------------------------

_DIFF_VALUE_RE = re.compile(r'"diff"\s*:\s*"')


def _salvage_diff_value(content: str) -> str | None:
    """Salvage a ``diff`` value from a truncated tool_result JSON
    string. The recorded step content is capped, so ``json.loads``
    fails on a cut value; the raw text still holds the escaped diff
    after the ``"diff": "`` marker — unescape it by hand."""
    match = _DIFF_VALUE_RE.search(content or "")
    if not match:
        return None
    tail = content[match.end():]
    # The value ends at an unescaped quote followed by } or , —
    # with truncation there is no terminator, so take the tail.
    end = len(tail)
    for index, char in enumerate(tail):
        if char == '"' and (index == 0 or tail[index - 1] != "\\"):
            # A closing quote only counts when followed by , or }
            # (a quote inside the diff is escaped, so this is the end).
            rest = tail[index + 1:].lstrip()
            if rest.startswith((",", "}")):
                end = index
                break
    raw = tail[:end]
    try:
        return json.loads(f'"{raw}"')
    except (ValueError, TypeError):
        return (raw.replace("\\n", "\n").replace('\\"', '"')
                .replace("\\\\", "\\"))


def _step_diff(step: dict) -> tuple[str | None, str, bool]:
    """The diff carried by one recorded tool_result step, if any.

    Returns ``(diff_text, path, truncated)``. A step that is not a
    write/edit tool result carries no diff. ``truncated`` is True
    when the recorded content hit the 2000-char record cap (or the
    diff had to be salvaged from a cut JSON string)."""
    if not isinstance(step, dict):
        return None, "", False
    if step.get("kind") != "tool_result":
        return None, "", False
    if str(step.get("tool") or "") not in ("write_file", "edit_file"):
        return None, "", False
    content = str(step.get("content") or "")
    truncated = len(content) >= 2000
    try:
        parsed = json.loads(content)
    except (ValueError, TypeError):
        parsed = None
    diff_text = None
    if isinstance(parsed, dict) and isinstance(parsed.get("diff"), str):
        diff_text = parsed["diff"]
    if diff_text is None:
        diff_text = _salvage_diff_value(content)
        if diff_text is not None:
            truncated = True
    path = ""
    if isinstance(parsed, dict):
        path = str(parsed.get("path") or "")
    return diff_text, path, truncated


def reconstruct_diff_from_steps(steps: list[dict] | None) -> dict:
    """Rebuild the run's diff from its recorded write/edit tool
    results. Each result carries the unified diff of that write;
    the scanner works on their concatenation. ``diff_truncated``
    is True when any contributing step hit the 2000-char record
    cap (or needed salvaging) — a PASS on such a diff is labelled
    partial in the verdict payload."""
    chunks: list[str] = []
    files: list[str] = []
    truncated = False
    for step in steps or []:
        diff_text, path, step_truncated = _step_diff(step)
        truncated = truncated or step_truncated
        if not diff_text:
            continue
        chunks.append(diff_text if diff_text.endswith("\n")
                      else diff_text + "\n")
        if path and path not in files:
            files.append(path)
    return {"diff": "".join(chunks), "files": files,
            "truncated": truncated, "source": "recorded-steps"}


def reconstruct_diff_from_git(files: list[str] | None,
                              root: str | Path | None = None) -> dict:
    """Rebuild the diff from git: tracked modifications vs HEAD for
    the run's touched files, plus untracked touched files rendered
    as new-file diffs (the ``crew.worker_diff`` shape). Returns an
    empty diff (never raises) when the workspace is not a git repo
    or git fails — the caller then reports 'no diff available'."""
    if not files:
        return {"diff": "", "files": [], "truncated": False,
                "source": "git", "reason": "no touched files recorded"}
    try:
        from .config import settings  # noqa: PLC0415 — lazy
        work_root = Path(root or settings.WORKSPACE_ROOT).resolve()
    except Exception:  # noqa: BLE001 — fall back to cwd
        work_root = Path.cwd()
    capped = False
    try:
        # P30-PERF: capture is capped at the budget the record
        # keeps (crew.worker_diff precedent, P28). Before, git
        # diff stdout and every untracked touched file were read
        # whole and only then truncated to _DIFF_CAP_CHARS, so a
        # run that dumped a huge generated file made this read
        # it all into memory on every verification. Output
        # within the cap is byte-identical; past it, truncated
        # says so honestly.
        # stderr to a temp file, not a pipe: reading stdout to
        # the cap while git fills a stderr pipe would deadlock.
        stderr_file = tempfile.TemporaryFile(mode="w+")
        # FIX14-BACKEND: literal pathspecs (a touched "*.env"
        # glob must not expand) + secret excludes, as in
        # code_workspace.git_diff.
        from .code_workspace import (
            SECRET_PATHSPEC_EXCLUDES, literal_pathspec)

        proc = subprocess.Popen(
            ["git", "-C", str(work_root), "diff", "HEAD", "--",
             *[literal_pathspec(str(f)) for f in files],
             *SECRET_PATHSPEC_EXCLUDES],
            stdout=subprocess.PIPE, stderr=stderr_file,
            text=True, **no_window_kwargs())
        try:
            diff_text = (proc.stdout.read(_DIFF_CAP_CHARS + 1)
                         if proc.stdout else "")
            capped = len(diff_text) > _DIFF_CAP_CHARS
            if capped:
                proc.kill()
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise
        if proc.returncode not in (0, -9) and not capped:
            stderr_file.seek(0)
            stderr = stderr_file.read(1000)
            return {"diff": "", "files": [], "truncated": False,
                    "source": "git",
                    "reason": "git diff failed: "
                    + (stderr or "").strip()[:200]}
        stderr_file.close()
        status = subprocess.run(
            ["git", "-C", str(work_root), "status", "--porcelain=v1"],
            capture_output=True, text=True, timeout=30, check=False, **no_window_kwargs())
        if status.returncode == 0:
            untracked = {line[3:].strip() for line in
                         status.stdout.splitlines()
                         if line.startswith("?? ")}
            from .code_workspace import is_secret_name

            for rel in sorted(set(files) & untracked):
                if len(diff_text) > _DIFF_CAP_CHARS:
                    capped = True
                    break
                # FIX14-BACKEND: secret-like / symlinked /
                # escaping untracked files never render.
                if is_secret_name(Path(rel).name):
                    continue
                target = work_root / rel
                if target.is_symlink() or not target.is_file():
                    continue
                try:
                    target.resolve().relative_to(work_root)
                except (OSError, ValueError):
                    continue
                budget = _DIFF_CAP_CHARS - len(diff_text) + 1
                try:
                    with target.open("rb") as handle:
                        raw = handle.read(budget + 1)
                except OSError:
                    continue
                if len(raw) > budget:
                    capped = True
                    raw = raw[:budget]
                content = raw.decode("utf-8", errors="replace")
                hunks = "".join(unified_diff(
                    [], content.splitlines(), fromfile="/dev/null",
                    tofile=f"b/{rel}", lineterm="\n"))
                if hunks:
                    diff_text += hunks if hunks.endswith("\n") \
                        else hunks + "\n"
    except (OSError, subprocess.SubprocessError) as exc:
        return {"diff": "", "files": [], "truncated": False,
                "source": "git", "reason": f"git failed: {exc}"}
    truncated = capped or len(diff_text) > _DIFF_CAP_CHARS
    return {"diff": diff_text[:_DIFF_CAP_CHARS], "files": list(files),
            "truncated": truncated, "source": "git"}


def obtain_run_diff(steps: list[dict] | None,
                    supplied: str | None = None) -> dict:
    """The route's diff resolution: explicit diff first, then the
    recorded tool_result diffs, then git. Returns the reconstruction
    dict; ``diff`` is empty when nothing could be obtained."""
    if (supplied or "").strip():
        return {"diff": supplied, "files": [], "truncated": False,
                "source": "supplied"}
    from_steps = reconstruct_diff_from_steps(steps)
    if (from_steps["diff"] or "").strip():
        return from_steps
    files_changed: list[str] = []
    for step in steps or []:
        if not isinstance(step, dict):
            continue
        if step.get("kind") == "tool_call" and str(
                step.get("tool") or "") in ("write_file", "edit_file"):
            args = step.get("tool_args") or {}
            path = args.get("path") if isinstance(args, dict) else None
            if path and str(path) not in files_changed:
                files_changed.append(str(path))
    return reconstruct_diff_from_git(files_changed)


# ---------------------------------------------------------------------------
# Recording (the P3-37 pattern: verdict as a step on the run)
# ---------------------------------------------------------------------------

def verification_step_content(result: dict) -> str:
    """The recorded ``kind="verification"`` step text."""
    verdict = result.get("verdict", "pass")
    findings = result.get("findings") or []
    ci = result.get("ci") or {}
    head = (f"Run verification: {verdict} "
            f"— {len(findings)} finding(s)")
    if result.get("diff_truncated"):
        head += " (partial diff — recorded steps were truncated)"
    lines = [head]
    for finding in findings[:10]:
        where = finding.get("file") or ""
        if finding.get("line"):
            where += f":{finding.get('line')}"
        lines.append(
            f"- {finding.get('rule')}"
            + (f" ({where})" if where else "")
            + f": {finding.get('detail') or finding.get('evidence')}")
    if ci:
        lines.append(
            f"CI: {ci.get('status') or 'unknown'}"
            + (f" ({ci.get('detail')})" if ci.get("detail") else ""))
    return "\n".join(lines)


def latest_verification_verdict(steps: list[dict] | None) -> dict | None:
    """The latest verification verdict recorded on a run's steps,
    or None. A verification step carries the verdict in ``tool_args``;
    older runs have no verification step and honestly report no
    verdict instead of a default."""
    for step in reversed(list(steps or [])):
        if not isinstance(step, dict) or step.get("kind") != "verification":
            continue
        args = step.get("tool_args") or {}
        if isinstance(args, dict) and args.get("verdict"):
            return {"verdict": str(args.get("verdict")),
                    "findings": args.get("findings") or [],
                    "ci": args.get("ci") or {},
                    "diff_source": args.get("diff_source") or "",
                    "diff_truncated": bool(args.get("diff_truncated")),
                    "content": str(step.get("content") or "")}
    return None


__all__ = [
    "check_ci_status",
    "latest_verification_verdict",
    "obtain_run_diff",
    "reconstruct_diff_from_git",
    "reconstruct_diff_from_steps",
    "scan_run_diff",
    "verification_step_content",
    "verify_run_diff",
]

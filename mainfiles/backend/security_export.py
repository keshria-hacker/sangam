"""security_export.py — P8-RESEARCH-1 (C16): defensive exports.

SARIF 2.1.0 + GitHub annotation CI output from scan findings, OWASP
coverage map over a finding set, scope.yaml (strict subset) parsing
and enforcement, and an evidence report drafted strictly from
validated findings. Defensive only: nothing here attacks anything,
scope files only ever narrow what is allowed, fix text is never
applied automatically.
"""
from __future__ import annotations

import hashlib
import re

from .security_guardrails import check_scope
from .security_poc import classify_finding, get_taxonomy

_LEVEL = {"critical": "error", "high": "error", "medium": "warning",
          "low": "note", "none": "none"}
_OWASP_ALL = [f"A{ i:02d}:2021" for i in range(1, 11)]


def _scrub(text: object, cap: int | None = None) -> str:
    """RAE-C: exports are made to share (SARIF to CI, evidence
    reports), but caller-supplied findings echoed unscrubbed —
    a secret in evidence/recommendation/title rode straight
    out, although scanner evidence is redacted at scan time.
    Scrub first, truncate after (a cap must not cut a key into
    a readable prefix)."""
    from .agent_runtime.approval import _scrub_preview_text

    cleaned = _scrub_preview_text(str(text or "")[:4000])
    return cleaned[:cap] if cap else cleaned


def _finding_fields(finding: dict) -> dict:
    if not isinstance(finding, dict):
        finding = {}
    try:
        line = int(finding.get("line") or 1)
    except (TypeError, ValueError):
        line = 1  # junk line numbers default, never crash export
    return {
        "rule": _scrub(finding.get("rule") or "unknown-rule", 200),
        "severity": str(finding.get("severity") or "medium").lower(),
        "file": _scrub(finding.get("file") or "<pasted code>", 500),
        "line": max(1, line),
        "evidence": _scrub(finding.get("evidence") or "", 500),
        "recommendation": _scrub(
            finding.get("recommendation") or "", 2000),
    }


def to_sarif(findings: list[dict], *, tool_name: str = "Sangam security review") -> dict:
    """SARIF 2.1.0 log. Rules deduped; severity -> level; stable
    partial fingerprints so CI can track a finding across runs."""
    rules: dict[str, dict] = {}
    results = []
    for raw in findings or []:
        f = _finding_fields(raw)
        if f["rule"] not in rules:
            classified = classify_finding(f)
            owasp = (classified.get("owasp") or {}).get("id", "")
            rules[f["rule"]] = {
                "id": f["rule"],
                "name": f["rule"],
                "shortDescription": {"text": f["rule"].replace("-", " ")},
                "fullDescription": {"text": f["recommendation"] or f["rule"]},
                "defaultConfiguration": {"level": _LEVEL.get(f["severity"], "warning")},
                "properties": {"tags": ["security"] + ([f"owasp/{owasp}"] if owasp else [])},
            }
        fingerprint = hashlib.sha256(
            f"{f['rule']}|{f['file']}|{f['line']}|{f['evidence']}".encode()
        ).hexdigest()[:32]
        results.append({
            "ruleId": f["rule"],
            "level": _LEVEL.get(f["severity"], "warning"),
            "message": {"text": f["recommendation"] or f["rule"]},
            "locations": [{"physicalLocation": {
                "artifactLocation": {"uri": f["file"]},
                "region": {"startLine": max(1, f["line"]),
                           "snippet": {"text": f["evidence"]}},
            }}],
            "partialFingerprints": {"sangam/v1": fingerprint},
        })
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {"name": tool_name, "version": "1.0",
                                "informationUri": "https://example.invalid/sangam",
                                "rules": list(rules.values())}},
            "results": results,
        }],
    }


def _gh_escape(text: str, *, prop: bool = False) -> str:
    out = text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    if prop:
        out = out.replace(":", "%3A").replace(",", "%2C")
    return out


def to_github_annotations(findings: list[dict]) -> str:
    """GitHub Actions workflow-command lines (::error/::warning/::notice)."""
    command = {"critical": "error", "high": "error", "medium": "warning",
               "low": "notice", "none": "notice"}
    lines = []
    for raw in findings or []:
        f = _finding_fields(raw)
        lines.append(
            f"::{command.get(f['severity'], 'warning')} "
            f"file={_gh_escape(f['file'], prop=True)},line={max(1, f['line'])},"
            f"title={_gh_escape(f['rule'], prop=True)}::"
            f"{_gh_escape(f['recommendation'] or f['rule'])}")
    return "\n".join(lines)


def owasp_coverage(findings: list[dict]) -> dict:
    """Which OWASP Top 10 2021 categories this finding set touches.

    Honest bar: "covered" means a finding mapped there; "no finding"
    never means "proven safe" — several categories are checklist-only
    for a static scanner and are labelled as such from the taxonomy.
    """
    taxonomy = {c.get("id"): c for c in get_taxonomy().get("categories", [])}
    counts: dict[str, int] = {}
    unmapped = 0
    for raw in findings or []:
        owasp = (classify_finding(_finding_fields(raw)).get("owasp") or {}).get("id")
        if owasp in _OWASP_ALL:
            counts[owasp] = counts.get(owasp, 0) + 1
        else:
            unmapped += 1
    categories = []
    for owasp_id in _OWASP_ALL:
        entry = taxonomy.get(owasp_id, {})
        categories.append({
            "id": owasp_id,
            "title": entry.get("title", ""),
            "findings": counts.get(owasp_id, 0),
            "status": ("findings" if counts.get(owasp_id)
                       else "no-finding-not-proof"),
            "checklist_only": not entry.get("automated", False),
        })
    return {"owasp_version": "OWASP Top 10 2021", "categories": categories,
            "unmapped_findings": unmapped,
            "note": "No finding in a category is not proof of safety; "
                    "checklist-only categories need human review."}


# ------------------------------------------------------------- scope.yaml

_HOST_RE = re.compile(r"^(\*\.)?[a-z0-9]([a-z0-9-]*[a-z0-9])?"
                      r"(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+(:\d{1,5})?$")


def parse_scope_yaml(text: str) -> dict:
    """Strict subset: top-level ``allow:``/``deny:`` host lists only.

    No YAML dependency and no YAML surprises: anchors, tags, nested
    maps and unknown keys are rejected with the line number. A scope
    file can only narrow access (deny wins in enforcement).
    """
    allow: list[str] = []
    deny: list[str] = []
    current: list[str] | None = None
    for lineno, raw in enumerate((text or "").splitlines(), start=1):
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        if line.strip() in ("allow:", "deny:"):
            current = allow if line.strip() == "allow:" else deny
            continue
        stripped = line.strip()
        if stripped.startswith("- "):
            if current is None:
                raise ValueError(f"line {lineno}: list item before allow:/deny:")
            host = stripped[2:].strip().strip("'\"").lower()
            if not _HOST_RE.match(host):
                raise ValueError(f"line {lineno}: not a host pattern: {host!r}")
            if host not in current:
                current.append(host)
            continue
        raise ValueError(
            f"line {lineno}: unsupported scope.yaml syntax: {stripped!r} "
            "(only allow:/deny: host lists are accepted)")
    if not allow:
        raise ValueError("scope file allows nothing: an allow: list is required")
    return {"allow": allow, "deny": deny}


def scope_allows(target: str, scope: dict) -> dict:
    """Enforce a parsed scope: deny wins, then allow must match
    (reusing the existing check_scope port/wildcard rules)."""
    denied = check_scope(target, list(scope.get("deny") or []))
    allowed = check_scope(target, list(scope.get("allow") or []))
    verdict = allowed and not denied
    return {"target": target, "allowed": verdict,
            "reason": ("denied by scope file" if denied else
                       "in scope" if allowed else "not in allow list")}


# --------------------------------------------------------- evidence report

VALIDATION_BAR = (
    "A finding is reported as validated only when its fixed, "
    "Sangam-authored demonstration reproduced the sink pattern in a "
    "sandbox (pattern-level proof, not reachability proof). "
    "Everything else is listed as unvalidated with its reason and "
    "must not be quoted as a confirmed vulnerability.")


def evidence_report(validated: list[dict], unvalidated: list[dict],
                    *, title: str = "Security review evidence") -> str:
    """Markdown drafted strictly from validated findings."""
    lines = [f"# {_scrub(title, 300)}", "", "## Validation bar", "",
             VALIDATION_BAR, "",
             f"## Validated findings ({len(validated or [])})", ""]
    if not validated:
        lines += ["None validated in this run.", ""]
    for raw in validated or []:
        f = _finding_fields(raw)
        classified = classify_finding(f)
        owasp = classified.get("owasp") or {}
        lines += [
            f"### {f['rule']} — {f['file']}:{f['line']}",
            "",
            f"- Severity: {f['severity']}"
            + (f" (CVSS {classified['score']})"
               if classified.get("score") else ""),
            f"- OWASP: {owasp.get('id', 'unmapped')} {owasp.get('title', '')}".rstrip(),
            f"- Evidence: `{f['evidence']}`",
            f"- Fix: {f['recommendation'] or 'See suggested patch; never auto-applied.'}",
            "",
        ]
    lines += [f"## Unvalidated candidates ({len(unvalidated or [])})", "",
              "Listed for human review; not confirmed vulnerabilities.", ""]
    for raw in unvalidated or []:
        f = _finding_fields(raw)
        reason = _scrub(
            (raw.get("reason") or raw.get("unvalidated_reason")
             if isinstance(raw, dict) else None)
            or "no demonstration reproduced it", 500)
        lines.append(f"- {f['rule']} — {f['file']}:{f['line']} — {reason}")
    lines.append("")
    return "\n".join(lines)

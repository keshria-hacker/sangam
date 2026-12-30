"""
security_poc.py — Phase 3 P3-14 (reference #61, defensive framing):
PoC-validated security review, built on the P3-7 static scanner.

Pipeline (role graph): recon -> exploit -> validate -> report.

* recon: the P3-7 ``scan_code`` static scan produces candidate findings
  (Finding -> Path -> Evidence shape).
* exploit: each candidate is matched to a fixed, Sangam-authored PoC
  template by (rule, evidence). The user's code is NEVER executed —
  the PoC is a fixed script that demonstrates the sink pattern with a
  malicious input (e.g. string-built SQL run against a throwaway
  in-memory SQLite DB). The scanned code supplies the finding, never
  the executed code.
* validate: the PoC runs in a bounded subprocess (see
  ``_run_poc_script``; process-level limits, NOT an OS sandbox) and the finding is ``validated`` only if the
  PoC prints its marker with exit code 0. Anything else — no PoC
  template for the rule, a missing runtime library, a timeout, a
  non-zero exit, a missing marker — stays ``unvalidated`` with a
  reason, and is listed separately, never silently dropped.
* report: validated findings carry CVSS + OWASP classification +
  reproduction steps + a suggested fix patch (text only — a patch is
  never applied automatically).

Honest limits (D-P314-1/3): validation is pattern-level, not a
reachability proof — a validated finding proves the sink pattern is
exploitable with attacker-controlled input, not that the flagged line
is reachable that way in the deployed app; that still needs human
review. The runner is process-level only (fresh temp cwd, stripped
env, timeout with process-group kill, output cap), not an OS
sandbox or container isolation — acceptable because only Sangam's
own fixed templates ever run inside it, never user code. CVSS scores
come from a fixed mapping table, not a live calculator.
"""
from __future__ import annotations

import os
import subprocess
import tempfile
import time

from .child_process import run_capped_sync, scrubbed_child_env
from .python_child import code_argv

from .security_scan import scan_code

MARKER = "POC_VALIDATED"
POC_TIMEOUT_SECONDS = 5
POC_OUTPUT_CAP = 4000
MAX_POCS_PER_RUN = 10
RUN_TIMEOUT_SECONDS = 60

VALIDATION_SCOPE = (
    "Pattern-level demonstration: the PoC shows the flagged sink "
    "pattern is exploitable with a malicious input in a bounded "
    "subprocess (not an OS sandbox). It "
    "does not prove the flagged line is reachable with "
    "attacker-controlled input in the deployed app."
)

# ---------------------------------------------------------------------------
# CVSS (v3.1, table-based approximation) + OWASP Top 10 2021 mapping.
# Keyed by scanner rule; secret-* rules are handled by prefix below.
# ---------------------------------------------------------------------------

_CVSS_BY_RULE: dict[str, dict] = {
    "injection-sql": {
        "score": 9.8,
        "vector": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
        "owasp": {"id": "A03:2021", "title": "Injection"},
    },
    "injection-eval": {
        "score": 9.8,
        "vector": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
        "owasp": {"id": "A03:2021", "title": "Injection"},
    },
    "injection-shell": {
        "score": 9.8,
        "vector": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
        "owasp": {"id": "A03:2021", "title": "Injection"},
    },
    "injection-template": {
        "score": 8.8,
        "vector": "CVSS:3.1/AV:N/AC:L/PR:N/UI:R/S:U/C:H/I:H/A:H",
        "owasp": {"id": "A03:2021", "title": "Injection"},
    },
    "unsafe-deserialization": {
        "score": 9.8,
        "vector": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
        "owasp": {"id": "A08:2021",
                  "title": "Software and Data Integrity Failures"},
    },
    "path-traversal": {
        "score": 7.5,
        "vector": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N",
        "owasp": {"id": "A01:2021", "title": "Broken Access Control"},
    },
}

_SECRET_CVSS = {
    "high": {
        "score": 7.5,
        "vector": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N",
        "owasp": {"id": "A02:2021", "title": "Cryptographic Failures"},
    },
    "low": {
        "score": 3.1,
        "vector": "CVSS:3.1/AV:N/AC:H/PR:N/UI:R/S:U/C:L/I:N/A:N",
        "owasp": {"id": "A02:2021", "title": "Cryptographic Failures"},
    },
}


def _cvss_severity(score: float) -> str:
    if score >= 9.0:
        return "critical"
    if score >= 7.0:
        return "high"
    if score >= 4.0:
        return "medium"
    if score > 0:
        return "low"
    return "none"


def classify_finding(finding: dict) -> dict:
    """Return {score, vector, severity, owasp} for a scanner finding."""
    entry = _CVSS_BY_RULE.get(finding["rule"])
    if entry is None and finding["rule"].startswith("secret-"):
        entry = _SECRET_CVSS.get(finding["severity"], _SECRET_CVSS["high"])
    if entry is None:
        entry = {
            "score": 0.0, "vector": "",
            "owasp": {"id": "unclassified", "title": "Unclassified"},
        }
    return {
        "score": entry["score"],
        "vector": entry["vector"],
        "severity": _cvss_severity(entry["score"]),
        "owasp": dict(entry["owasp"]),
    }


# ---------------------------------------------------------------------------
# Vulnerability taxonomy (checklist). ``automated`` says whether this
# run can demonstrate the category; the rest are checklist items the
# reviewer works through by hand — the taxonomy never claims coverage
# it does not have.
# ---------------------------------------------------------------------------

TAXONOMY: list[dict] = [
    {"id": "A01:2021", "title": "Broken Access Control",
     "covers": ["IDOR", "privilege escalation", "auth bypass",
                "path traversal"],
     "automated": True, "scanner_rules": ["path-traversal"]},
    {"id": "A02:2021", "title": "Cryptographic Failures",
     "covers": ["hardcoded secrets", "exposed credentials"],
     "automated": False, "scanner_rules": ["secret-*"],
     "note": "Scanner flags secrets; no PoC ever exercises a secret."},
    {"id": "A03:2021", "title": "Injection",
     "covers": ["SQL injection", "NoSQL injection", "OS command injection",
                "SSTI", "code injection (eval/exec)", "XSS"],
     "automated": True,
     "scanner_rules": ["injection-sql", "injection-eval",
                       "injection-shell", "injection-template"]},
    {"id": "A04:2021", "title": "Insecure Design",
     "covers": ["business-logic flaws", "race conditions",
                "payment manipulation", "workflow bypass"],
     "automated": False, "scanner_rules": [],
     "note": "No static pattern demonstrates a business-logic flaw; "
             "review by hand against the intended workflow."},
    {"id": "A05:2021", "title": "Security Misconfiguration",
     "covers": ["SSRF", "XXE", "verbose errors", "unsafe defaults"],
     "automated": False, "scanner_rules": [],
     "note": "No automated check in this run."},
    {"id": "A07:2021", "title": "Identification and Authentication Failures",
     "covers": ["JWT flaws", "session fixation", "weak session handling"],
     "automated": False, "scanner_rules": [],
     "note": "No automated check in this run."},
    {"id": "A08:2021", "title": "Software and Data Integrity Failures",
     "covers": ["unsafe deserialization", "untrusted updates"],
     "automated": True, "scanner_rules": ["unsafe-deserialization"]},
    {"id": "A10:2021", "title": "Server-Side Request Forgery (SSRF)",
     "covers": ["SSRF", "unvalidated outbound requests"],
     "automated": False, "scanner_rules": [],
     "note": "No automated check in this run."},
    {"id": "API", "title": "API security",
     "covers": ["mass assignment", "rate-limit bypass",
                "excessive data exposure"],
     "automated": False, "scanner_rules": [],
     "note": "No automated check in this run."},
]


def get_taxonomy() -> dict:
    """Return the checklist taxonomy (static data, no scan)."""
    return {"owasp_version": "OWASP Top 10 2021",
            "categories": [dict(c) for c in TAXONOMY]}


# ---------------------------------------------------------------------------
# Fix patches: suggested unified-diff text per rule. Suggestions only —
# never applied automatically; the caller reviews and applies by hand.
# ---------------------------------------------------------------------------

_FIX_PATCHES: dict[str, str] = {
    "injection-sql": (
        "--- a/app.py\n+++ b/app.py\n"
        "- cursor.execute(f\"SELECT * FROM users WHERE name = '{name}'\")\n"
        "+ cursor.execute(\"SELECT * FROM users WHERE name = ?\", (name,))\n"
        "# Build SQL with parameter placeholders; never interpolate or\n"
        "# concatenate values into the query string."
    ),
    "injection-eval": (
        "--- a/app.py\n+++ b/app.py\n"
        "- result = eval(user_input)\n"
        "+ import ast\n"
        "+ result = ast.literal_eval(user_input)\n"
        "# Parse the input as data (json.loads / ast.literal_eval) instead\n"
        "# of evaluating it as code."
    ),
    "injection-shell": (
        "--- a/app.py\n+++ b/app.py\n"
        "- subprocess.run(cmd, shell=True)\n"
        "+ subprocess.run([\"mytool\", arg], shell=False)\n"
        "# Pass the command as an argument list with shell=False so no\n"
        "# shell interprets user-controlled text."
    ),
    "injection-template": (
        "--- a/app.py\n+++ b/app.py\n"
        "- render_template_string(f\"Hello {name}\")\n"
        "+ render_template(\"hello.html\", name=name)\n"
        "# Render a fixed template file and pass user data as template\n"
        "# variables; never render untrusted strings as templates."
    ),
    "unsafe-deserialization": (
        "--- a/app.py\n+++ b/app.py\n"
        "- obj = pickle.loads(data)\n"
        "+ import json\n"
        "+ obj = json.loads(data)\n"
        "# Never unpickle untrusted data. Use a safe format such as JSON;\n"
        "# for YAML use yaml.safe_load."
    ),
    "path-traversal": (
        "--- a/app.py\n+++ b/app.py\n"
        "- f = open(user_path)\n"
        "+ from pathlib import Path\n"
        "+ root = Path(\"allowed\").resolve()\n"
        "+ cand = (root / user_path).resolve()\n"
        "+ assert cand.is_relative_to(root)\n"
        "+ f = open(cand)\n"
        "# Resolve the path against an allowed directory and reject\n"
        "# anything that escapes it."
    ),
}

_SECRET_FIX_PATCH = (
    "--- a/app.py\n+++ b/app.py\n"
    "- api_key = \"<hardcoded secret>\"\n"
    "+ import os\n"
    "+ api_key = os.environ[\"API_KEY\"]\n"
    "# Load the credential from the environment or a secret store at\n"
    "# runtime, and rotate it if it was ever committed."
)


def fix_patch_for(finding: dict) -> str:
    """Suggested fix patch text for a finding (never auto-applied)."""
    if finding["rule"].startswith("secret-"):
        return _SECRET_FIX_PATCH
    return _FIX_PATCHES.get(
        finding["rule"],
        "# No suggested patch for this rule — fix by hand following "
        "the recommendation on the finding.",
    )


# ---------------------------------------------------------------------------
# PoC templates. Fixed scripts, authored by Sangam. Each prints MARKER
# (plus evidence) only when the flaw actually demonstrates; the runner
# treats marker + exit 0 as validated. No template reads the scanned
# code, the network, or the real filesystem outside its temp cwd.
# ---------------------------------------------------------------------------

_POC_SQL = """
import sqlite3
conn = sqlite3.connect(":memory:")
conn.execute("CREATE TABLE users (name TEXT, role TEXT)")
conn.execute("INSERT INTO users VALUES ('alice', 'user')")
conn.execute("INSERT INTO users VALUES ('bob', 'user')")
# Attacker-controlled value concatenated into the query, exactly as
# the flagged pattern does it.
attacker = "' OR '1'='1"
query = "SELECT name FROM users WHERE name = '" + attacker + "'"
rows = conn.execute(query).fetchall()
print("query:", query)
print("rows returned:", len(rows), "of 2 in table")
if len(rows) == 2:
    print("POC_VALIDATED")
"""

_POC_EVAL = """
result = eval("7*7")
print("eval result:", result)
if result == 49:
    print("POC_VALIDATED")
"""

_POC_EXEC = """
namespace = {}
exec("MARKER = 7*7", namespace)
print("exec result:", namespace.get("MARKER"))
if namespace.get("MARKER") == 49:
    print("POC_VALIDATED")
"""

_POC_SHELL = """
import subprocess
r = subprocess.run("echo ok; echo POC_VALIDATED", shell=True,
                   capture_output=True, text=True)
print(r.stdout.strip())
"""

_POC_SSTI = """
from jinja2 import Template
rendered = Template("{{ 7*7 }}").render()
print("rendered:", rendered)
if rendered.strip() == "49":
    print("POC_VALIDATED")
"""

_POC_PICKLE = """
import pickle
class _Exploit:
    def __reduce__(self):
        return (eval, ("7*7",))
payload = pickle.dumps(_Exploit())
result = pickle.loads(payload)
print("unpickled result:", result)
if result == 49:
    print("POC_VALIDATED")
"""

_POC_YAML = """
import yaml
doc = yaml.load("x: !!python/object/apply:builtins.eval ['7*7']",
                Loader=yaml.Loader)
print("loaded:", doc)
if doc.get("x") == 49:
    print("POC_VALIDATED")
"""

_POC_TRAVERSAL = """
from pathlib import Path
allowed = Path("allowed").resolve()
candidate = (allowed / ".." / "secret.txt").resolve()
print("allowed:", allowed)
print("candidate:", candidate)
if not str(candidate).startswith(str(allowed)):
    print("POC_VALIDATED")
"""

# (rule, evidence-substring) -> (template name, script). Evidence is
# matched, never interpolated into the script.
_POC_DISPATCH: list[tuple[str, str, str, str]] = [
    ("injection-sql", "", "sql", _POC_SQL),
    ("injection-eval", "eval(", "eval", _POC_EVAL),
    ("injection-eval", "exec(", "exec", _POC_EXEC),
    ("injection-shell", "", "shell", _POC_SHELL),
    ("injection-template", "render_template_string", "ssti", _POC_SSTI),
    ("unsafe-deserialization", "pickle", "pickle", _POC_PICKLE),
    ("unsafe-deserialization", "yaml.load", "yaml", _POC_YAML),
    ("path-traversal", "", "traversal", _POC_TRAVERSAL),
]

_UNVALIDATED_NO_POC = {
    "injection-template": (
        "No JavaScript runtime in the PoC sandbox, so a browser-side "
        "template/XSS sink cannot be demonstrated here."
    ),
    "unsafe-deserialization": (
        "No safe PoC template for this deserializer in this run."
    ),
}
_SECRET_UNVALIDATED_REASON = (
    "A proof-of-concept would need to use the secret itself; secrets "
    "are never exercised, so this finding stays unvalidated."
)


def _dispatch_poc(finding: dict) -> tuple[str, str] | None:
    """Return (template name, script) for a finding, or None."""
    evidence = finding.get("evidence", "")
    for rule, needle, name, script in _POC_DISPATCH:
        if finding["rule"] == rule and needle in evidence:
            return name, script
    return None


def _unvalidated_reason(finding: dict) -> str:
    if finding["rule"].startswith("secret-"):
        return _SECRET_UNVALIDATED_REASON
    return _UNVALIDATED_NO_POC.get(
        finding["rule"],
        "No PoC template covers this rule in this run.",
    )


def _run_poc_script(script: str) -> dict:
    """Run one fixed PoC template in a bounded subprocess.

    ``python -I`` (isolated: no PYTHONPATH, no user site), fresh temp
    dir as cwd, secret-scrubbed allowlist env, 5 s timeout with
    process-group kill, 4 KB output cap read while running. This is
    process-level bounding, NOT an OS sandbox — safe only because
    the script is a fixed Sangam template, never user code.
    Returns {validated, output, returncode, duration_ms, error}.
    """
    started = time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix="sangam-poc-") as tmp:
            result = run_capped_sync(
                code_argv(script, isolated=True), cwd=tmp,
                env=scrubbed_child_env({"PYTHONPATH": ""}),
                timeout=POC_TIMEOUT_SECONDS,
                cap_bytes=POC_OUTPUT_CAP)
            stdout = result.stdout_text()
            output = (stdout + result.stderr_text())[:POC_OUTPUT_CAP]
            if result.timed_out:
                return {
                    "validated": False, "output": output,
                    "returncode": None,
                    "duration_ms": round(
                        (time.monotonic() - started) * 1000, 1),
                    "error": f"PoC timed out after {POC_TIMEOUT_SECONDS}s",
                }
            return {
                "validated": result.returncode == 0 and MARKER in stdout,
                "output": output,
                "returncode": result.returncode,
                "duration_ms": round(
                    (time.monotonic() - started) * 1000, 1),
                "error": None,
            }
    except OSError as exc:
        return {
            "validated": False,
            "output": "",
            "returncode": None,
            "duration_ms": round((time.monotonic() - started) * 1000, 1),
            "error": f"PoC could not run: {exc}",
        }

def validate_finding(finding: dict) -> dict:
    """Validate one candidate finding; returns the enriched finding.

    Enrichment: status, cvss, owasp, poc (or null),
    unvalidated_reason (or null), fix_patch, validation_scope.
    The input finding dict is not mutated.
    """
    enriched = dict(finding)
    classification = classify_finding(finding)
    enriched["cvss"] = classification
    enriched["owasp"] = classification["owasp"]
    enriched["fix_patch"] = fix_patch_for(finding)
    enriched["validation_scope"] = VALIDATION_SCOPE
    dispatched = _dispatch_poc(finding)
    if dispatched is None:
        enriched["status"] = "unvalidated"
        enriched["poc"] = None
        enriched["unvalidated_reason"] = _unvalidated_reason(finding)
        return enriched
    name, script = dispatched
    result = _run_poc_script(script)
    enriched["poc"] = {
        "template": name,
        "output": result["output"],
        "returncode": result["returncode"],
        "duration_ms": result["duration_ms"],
        "error": result["error"],
    }
    if result["validated"]:
        enriched["status"] = "validated"
        enriched["unvalidated_reason"] = None
    else:
        enriched["status"] = "unvalidated"
        reason = result["error"] or (
            "PoC ran but the exploit marker was not produced, so the "
            "flaw did not demonstrate in the sandbox."
        )
        enriched["unvalidated_reason"] = reason
    return enriched


def run_poc_review(code: str, language: str | None = None,
                   filename: str | None = None) -> dict:
    """Run recon -> exploit -> validate -> report over pasted code.

    Returns {language, filename, stages, validated, unvalidated,
    summary}. Nothing is persisted; the response is the report.
    """
    started = time.monotonic()
    scan = scan_code(code, language=language, filename=filename)
    candidates = scan["findings"]
    stages = [{
        "name": "recon",
        "status": "done",
        "detail": f"Static scan found {len(candidates)} candidate(s).",
    }]
    validated: list[dict] = []
    unvalidated: list[dict] = []
    budget_left = MAX_POCS_PER_RUN
    for finding in candidates:
        if budget_left <= 0 and _dispatch_poc(finding) is not None:
            enriched = dict(finding)
            classification = classify_finding(finding)
            enriched["cvss"] = classification
            enriched["owasp"] = classification["owasp"]
            enriched["fix_patch"] = fix_patch_for(finding)
            enriched["validation_scope"] = VALIDATION_SCOPE
            enriched["status"] = "unvalidated"
            enriched["poc"] = None
            enriched["unvalidated_reason"] = (
                f"PoC budget exhausted ({MAX_POCS_PER_RUN} per run); "
                "re-run on a smaller snippet to validate this candidate."
            )
            unvalidated.append(enriched)
            continue
        if _dispatch_poc(finding) is not None:
            budget_left -= 1
        enriched = validate_finding(finding)
        (validated if enriched["status"] == "validated"
         else unvalidated).append(enriched)
        if time.monotonic() - started > RUN_TIMEOUT_SECONDS:
            break
    stages.append({
        "name": "exploit",
        "status": "done",
        "detail": f"PoC generated for "
                  f"{sum(1 for f in validated + unvalidated if f['poc'])} "
                  f"candidate(s).",
    })
    stages.append({
        "name": "validate",
        "status": "done",
        "detail": f"{len(validated)} validated, {len(unvalidated)} "
                  "unvalidated in the sandbox.",
    })
    stages.append({
        "name": "report",
        "status": "done",
        "detail": "Validated findings carry CVSS + OWASP + fix patch; "
                  "unvalidated candidates are listed with reasons.",
    })
    by_severity = {
        level: sum(1 for f in validated if f["severity"] == level)
        for level in ("high", "medium", "low")
    }
    max_cvss = max((f["cvss"]["score"] for f in validated), default=0.0)
    return {
        "language": scan["language"],
        "filename": filename or "<pasted code>",
        "stages": stages,
        "validated": validated,
        "unvalidated": unvalidated,
        "summary": {
            "candidates": len(candidates),
            "validated": len(validated),
            "unvalidated": len(unvalidated),
            "by_severity": by_severity,
            "max_cvss": max_cvss,
            "duration_ms": round((time.monotonic() - started) * 1000, 1),
        },
    }
